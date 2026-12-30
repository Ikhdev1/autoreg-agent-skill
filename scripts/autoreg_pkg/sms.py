"""Built-in SMS verification providers (buy, poll code, cancel/finish, balance).

Supported providers:
- `mock`        : local mock_site.py endpoints for end-to-end testing
- `herosms`     : SMS-Activate-compatible handler_api.php (also `sms_activate`)
- `5sim`        : 5sim.net REST API (`Bearer` token)
- `smspool`     : api.smspool.net REST API
- `custom_http` : declarative YAML HTTP endpoints (buy / status / cancel / finish)
"""
from __future__ import annotations

import re
import time
from dataclasses import dataclass, field
from typing import Any

import requests

from .config import Settings
from .mail import _deep, _fill, extract_code
from .util import ConfigError, SmsError, SmsTimeout, redact


@dataclass
class SmsOrder:
    id: str
    phone: str
    provider: str
    meta: dict[str, Any] = field(default_factory=dict)


@dataclass
class SmsResult:
    code: str
    text: str
    order: SmsOrder


def _sms_request(method: str, url: str, *, headers: dict[str, str] | None = None,
                 params: dict[str, Any] | None = None, data: dict[str, Any] | None = None,
                 json_body: Any = None, timeout: float = 30.0, retries: int = 3,
                 expect_json: bool = True) -> Any:
    last: Exception | None = None
    for attempt in range(retries):
        try:
            response = requests.request(
                method, url, headers=headers, params=params,
                data=data, json=json_body, timeout=timeout,
            )
        except requests.RequestException as exc:
            last = exc
            if attempt < retries - 1:
                time.sleep(0.8 * (attempt + 1))
                continue
            raise SmsError(f"network error {method} {redact(url)}: {redact(exc)}") from exc
        if response.status_code == 429:
            last = SmsError(f"HTTP 429 {method} {redact(url)}")
            if attempt < retries - 1:
                retry_after = response.headers.get("Retry-After")
                try:
                    wait = min(15.0, max(0.5, float(retry_after))) if retry_after else 1.0 * (attempt + 1)
                except ValueError:
                    wait = 1.0 * (attempt + 1)
                time.sleep(wait)
                continue
            raise last
        if 500 <= response.status_code < 600:
            last = SmsError(f"HTTP {response.status_code} {method} {redact(url)}")
            if attempt < retries - 1:
                time.sleep(0.8 * (attempt + 1))
                continue
            raise last
        if response.status_code >= 400:
            raise SmsError(
                f"HTTP {response.status_code} {method} {redact(url)}: {redact(response.text[:300])}"
            )
        if not expect_json:
            return response.text
        if not response.content:
            return None
        try:
            return response.json()
        except ValueError:
            return response.text
    raise SmsError(f"retries exhausted {method} {redact(url)} ({last})")


def _norm_phone(phone: str) -> str:
    cleaned = str(phone).strip()
    if not cleaned:
        raise SmsError("SMS provider returned an empty phone number")
    return cleaned if cleaned.startswith("+") else "+" + cleaned


def _extract_sms_code(raw_code: str, text: str, code_regex: str | None) -> str:
    if code_regex:
        match = re.search(code_regex, text or raw_code, re.I | re.M)
        if match:
            return (match.group(1) if match.groups() else match.group(0)).strip()
    if raw_code:
        candidate = str(raw_code).strip()
        if len(candidate) <= 12 and any(ch.isdigit() for ch in candidate):
            return candidate
    if text:
        extracted, _ = extract_code(text)
        if extracted:
            return extracted
    return str(raw_code or text).strip()


class SmsProvider:
    name = "base"

    def __init__(self, cfg: dict[str, Any] | None = None):
        self.cfg = dict(cfg or {})
        self.settings: Settings | None = None

    def buy(self, *, service: str | None = None, country: str | None = None,
            operator: str | None = None) -> SmsOrder:
        raise NotImplementedError

    def status(self, order: SmsOrder) -> tuple[str, str, str]:
        """Return (state, code, full_text) where state is wait|ok|cancel."""
        raise NotImplementedError

    def cancel(self, order: SmsOrder) -> None:
        pass

    def finish(self, order: SmsOrder) -> None:
        pass

    def balance(self) -> float | None:
        return None

    def close(self) -> None:
        pass

    def wait_code(self, order: SmsOrder, *, timeout: float = 300.0,
                  interval: float = 5.0, code_regex: str | None = None,
                  stop_event: Any = None) -> SmsResult:
        deadline = time.time() + timeout
        errors = 0
        polls = 0
        while time.time() < deadline:
            if stop_event is not None and stop_event.is_set():
                raise SmsError("stopped while waiting for SMS")
            try:
                state, code, text = self.status(order)
                errors = 0
            except SmsError:
                errors += 1
                if errors >= 5:
                    raise
                time.sleep(interval)
                continue
            polls += 1
            if state == "ok":
                final = _extract_sms_code(code, text, code_regex)
                if not final:
                    raise SmsError("SMS received without an extractable code")
                return SmsResult(code=final, text=text or final, order=order)
            if state == "cancel":
                raise SmsError(f"SMS order {order.id} cancelled by provider")
            time.sleep(interval)
        raise SmsTimeout(f"no SMS code in {timeout:.0f}s after {polls} polls")


class MockSmsProvider(SmsProvider):
    name = "mock"

    def __init__(self, cfg: dict[str, Any] | None = None):
        super().__init__(cfg)
        self.base = str(self.cfg.get("base") or "http://127.0.0.1:8765").rstrip("/")

    def buy(self, *, service: str | None = None, country: str | None = None,
            operator: str | None = None) -> SmsOrder:
        data = _sms_request("POST", f"{self.base}/api/sms/buy", json_body={
            "service": service or self.cfg.get("service") or "mock",
            "country": country or self.cfg.get("country") or "us",
            "operator": operator or self.cfg.get("operator") or "any",
        })
        order_id = str((data or {}).get("id") or "")
        phone = str((data or {}).get("phone") or "")
        if not order_id or not phone:
            raise SmsError(f"mock SMS buy failed: {redact(data)}")
        return SmsOrder(id=order_id, phone=_norm_phone(phone), provider=self.name,
                        meta={"base": self.base})

    def status(self, order: SmsOrder) -> tuple[str, str, str]:
        base = order.meta.get("base", self.base)
        data = _sms_request("GET", f"{base}/api/sms/status", params={"id": order.id})
        state = str((data or {}).get("status") or "wait").lower()
        if state in {"ok", "received", "ready"}:
            return "ok", str((data or {}).get("code") or ""), str((data or {}).get("text") or "")
        if state in {"cancel", "cancelled", "canceled", "timeout"}:
            return "cancel", "", ""
        return "wait", "", ""

    def cancel(self, order: SmsOrder) -> None:
        base = order.meta.get("base", self.base)
        _sms_request("POST", f"{base}/api/sms/cancel", json_body={"id": order.id})

    def finish(self, order: SmsOrder) -> None:
        base = order.meta.get("base", self.base)
        _sms_request("POST", f"{base}/api/sms/finish", json_body={"id": order.id})

    def balance(self) -> float | None:
        data = _sms_request("GET", f"{self.base}/api/sms/balance")
        val = (data or {}).get("balance")
        return float(val) if val is not None else None


class SMSActivateCompatibleProvider(SmsProvider):
    """Parameterized handler_api.php client (HeroSMS, SMS-Man, Tiger, Grizzly, VAK).

    Note: legacy SMS-Activate (`sms-activate.org/.io/.ru/.ae`) permanently shut
    down in December 2025. Always point `base` at an active successor/clone.
    """

    name = "sms_activate_compat"
    default_base = "https://hero-sms.com/stubs/handler_api.php"

    def __init__(self, cfg: dict[str, Any] | None = None):
        super().__init__(cfg)
        self.base = str(self.cfg.get("base") or self.default_base).rstrip("/")
        self.key = self.cfg.get("key") or self.cfg.get("api_key")
        if not self.key:
            raise ConfigError(f"sms.{self.name} requires key")
        self.default_service = str(self.cfg.get("service") or "ot")
        self.default_country = str(self.cfg.get("country") or "0")
        self.max_price = self.cfg.get("max_price")

    def _call(self, **params: Any) -> str:
        query = {"api_key": self.key, **{k: v for k, v in params.items() if v is not None}}
        text = _sms_request("GET", self.base, params=query, expect_json=False)
        return str(text or "").strip()

    def buy(self, *, service: str | None = None, country: str | None = None,
            operator: str | None = None) -> SmsOrder:
        params: dict[str, Any] = {
            "action": "getNumber",
            "service": service or self.default_service,
            "country": country or self.default_country,
        }
        if operator or self.cfg.get("operator"):
            params["operator"] = operator or self.cfg.get("operator")
        if self.max_price is not None:
            params["maxPrice"] = self.max_price
        text = self._call(**params)
        if not text.startswith("ACCESS_NUMBER:"):
            raise SmsError(f"{self.name} getNumber failed: {redact(text)}")
        parts = text.split(":", 2)
        if len(parts) != 3:
            raise SmsError(f"{self.name} unexpected getNumber response: {redact(text)}")
        return SmsOrder(id=parts[1].strip(), phone=_norm_phone(parts[2]), provider=self.name)

    def status(self, order: SmsOrder) -> tuple[str, str, str]:
        text = self._call(action="getStatus", id=order.id)
        if text.startswith("STATUS_OK:"):
            code = text.split(":", 1)[1].strip()
            return "ok", code, text
        if text == "STATUS_WAIT_CODE" or text.startswith("STATUS_WAIT"):
            return "wait", "", ""
        if text == "STATUS_CANCEL":
            return "cancel", "", ""
        raise SmsError(f"{self.name} getStatus failed: {redact(text)}")

    def cancel(self, order: SmsOrder) -> None:
        self._call(action="setStatus", status=8, id=order.id)

    def finish(self, order: SmsOrder) -> None:
        self._call(action="setStatus", status=6, id=order.id)

    def balance(self) -> float | None:
        text = self._call(action="getBalance")
        if text.startswith("ACCESS_BALANCE:"):
            return float(text.split(":", 1)[1].strip())
        raise SmsError(f"{self.name} getBalance failed: {redact(text)}")


class HeroSmsProvider(SMSActivateCompatibleProvider):
    """HeroSMS (`hero-sms.com`), designated successor to shut-down SMS-Activate."""

    name = "herosms"
    default_base = "https://hero-sms.com/stubs/handler_api.php"


class SmsManProvider(SMSActivateCompatibleProvider):
    name = "sms_man"
    default_base = "https://api.sms-man.com/stubs/handler_api.php"


class TigerSmsProvider(SMSActivateCompatibleProvider):
    name = "tiger_sms"
    default_base = "https://api.tiger-sms.com/stubs/handler_api.php"


class GrizzlySmsProvider(SMSActivateCompatibleProvider):
    name = "grizzlysms"
    default_base = "https://api.grizzlysms.com/stubs/handler_api.php"


class VakSmsProvider(SMSActivateCompatibleProvider):
    name = "vak_sms"
    default_base = "https://vak-sms.com/stubs/handler_api.php"


class FiveSimProvider(SmsProvider):
    """5sim.net REST API client."""

    name = "5sim"

    def __init__(self, cfg: dict[str, Any] | None = None):
        super().__init__(cfg)
        self.base = str(self.cfg.get("base") or "https://5sim.net/v1").rstrip("/")
        self.key = self.cfg.get("key") or self.cfg.get("token") or self.cfg.get("api_key")
        if not self.key:
            raise ConfigError("sms.5sim requires key/token")
        self.default_country = str(self.cfg.get("country") or "any")
        self.default_operator = str(self.cfg.get("operator") or "any")
        self.default_service = str(self.cfg.get("service") or self.cfg.get("product") or "")

    def _headers(self) -> dict[str, str]:
        return {"Authorization": f"Bearer {self.key}", "Accept": "application/json"}

    def buy(self, *, service: str | None = None, country: str | None = None,
            operator: str | None = None) -> SmsOrder:
        product = service or self.default_service
        if not product:
            raise ConfigError("sms.5sim requires service/product")
        c = country or self.default_country
        op = operator or self.default_operator
        data = _sms_request("GET", f"{self.base}/user/buy/activation/{c}/{op}/{product}",
                            headers=self._headers())
        if not isinstance(data, dict) or not data.get("id") or not data.get("phone"):
            raise SmsError(f"5sim buy failed: {redact(data)}")
        return SmsOrder(id=str(data["id"]), phone=_norm_phone(str(data["phone"])),
                        provider=self.name, meta=data)

    def status(self, order: SmsOrder) -> tuple[str, str, str]:
        data = _sms_request("GET", f"{self.base}/user/check/{order.id}", headers=self._headers())
        if not isinstance(data, dict):
            raise SmsError(f"5sim check unexpected response: {redact(data)}")
        state = str(data.get("status") or "").upper()
        sms_list = data.get("sms") or []
        if state in {"RECEIVED", "FINISHED"} and sms_list:
            newest = sms_list[-1] or {}
            return "ok", str(newest.get("code") or ""), str(newest.get("text") or "")
        if state in {"CANCELED", "CANCELLED", "TIMEOUT", "BANNED"}:
            return "cancel", "", ""
        return "wait", "", ""

    def cancel(self, order: SmsOrder) -> None:
        _sms_request("GET", f"{self.base}/user/cancel/{order.id}", headers=self._headers())

    def finish(self, order: SmsOrder) -> None:
        _sms_request("GET", f"{self.base}/user/finish/{order.id}", headers=self._headers())

    def balance(self) -> float | None:
        data = _sms_request("GET", f"{self.base}/user/profile", headers=self._headers())
        if isinstance(data, dict) and data.get("balance") is not None:
            return float(data["balance"])
        return None


class SmsPoolProvider(SmsProvider):
    """SMSPool REST API client."""

    name = "smspool"

    def __init__(self, cfg: dict[str, Any] | None = None):
        super().__init__(cfg)
        self.base = str(self.cfg.get("base") or "https://api.smspool.net").rstrip("/")
        self.key = self.cfg.get("key") or self.cfg.get("api_key")
        if not self.key:
            raise ConfigError("sms.smspool requires key")
        self.default_country = str(self.cfg.get("country") or "1")
        self.default_service = str(self.cfg.get("service") or "")

    def buy(self, *, service: str | None = None, country: str | None = None,
            operator: str | None = None) -> SmsOrder:
        svc = service or self.default_service
        if not svc:
            raise ConfigError("sms.smspool requires service")
        payload: dict[str, Any] = {
            "key": self.key,
            "country": country or self.default_country,
            "service": svc,
        }
        if operator or self.cfg.get("operator"):
            payload["pool"] = operator or self.cfg.get("operator")
        data = _sms_request("POST", f"{self.base}/purchase/sms", data=payload)
        if not isinstance(data, dict) or not data.get("success"):
            raise SmsError(f"smspool purchase failed: {redact(data)}")
        order_id = str(data.get("order_id") or data.get("orderid") or "")
        phone = str(data.get("phonenumber") or data.get("number") or "")
        if not order_id or not phone:
            raise SmsError(f"smspool purchase missing order_id/phonenumber: {redact(data)}")
        return SmsOrder(id=order_id, phone=_norm_phone(phone), provider=self.name, meta=data)

    def status(self, order: SmsOrder) -> tuple[str, str, str]:
        data = _sms_request("POST", f"{self.base}/sms/check",
                            data={"key": self.key, "orderid": order.id})
        if not isinstance(data, dict):
            raise SmsError(f"smspool check unexpected response: {redact(data)}")
        status_val = data.get("status")
        if str(status_val) == "3" or str(status_val).lower() == "completed":
            return "ok", str(data.get("sms") or ""), str(data.get("full_sms") or "")
        if str(status_val) in {"2", "4", "6"} or str(status_val).lower() in {"expired", "cancelled", "refunded"}:
            return "cancel", "", ""
        return "wait", "", ""

    def cancel(self, order: SmsOrder) -> None:
        _sms_request("POST", f"{self.base}/sms/cancel",
                     data={"key": self.key, "orderid": order.id})

    def balance(self) -> float | None:
        data = _sms_request("POST", f"{self.base}/request/balance", data={"key": self.key})
        if isinstance(data, dict) and data.get("balance") is not None:
            return float(data["balance"])
        return None


class CustomHttpSmsProvider(SmsProvider):
    """Declarative YAML HTTP SMS provider."""

    name = "custom_http"

    def __init__(self, cfg: dict[str, Any] | None = None):
        super().__init__(cfg)
        self.base = str(self.cfg.get("base") or "").rstrip("/")
        if not self.base:
            raise ConfigError("sms.custom_http requires base")
        self.headers = dict(self.cfg.get("headers") or {})
        self.buy_cfg = dict(self.cfg.get("buy") or {})
        self.status_cfg = dict(self.cfg.get("status") or {})
        self.cancel_cfg = dict(self.cfg.get("cancel") or {})
        self.finish_cfg = dict(self.cfg.get("finish") or {})

    def _exec(self, endpoint_cfg: dict[str, Any], mapping: dict[str, str]) -> Any:
        method = str(endpoint_cfg.get("method") or "GET").upper()
        path = _fill(str(endpoint_cfg.get("path") or ""), mapping)
        params = _fill(endpoint_cfg.get("query"), mapping)
        json_body = _fill(endpoint_cfg.get("json"), mapping)
        return _sms_request(method, self.base + path, headers=self.headers,
                            params=params, json_body=json_body)

    def buy(self, *, service: str | None = None, country: str | None = None,
            operator: str | None = None) -> SmsOrder:
        mapping = {
            "service": str(service or self.cfg.get("service") or ""),
            "country": str(country or self.cfg.get("country") or ""),
            "operator": str(operator or self.cfg.get("operator") or ""),
        }
        data = self._exec(self.buy_cfg, mapping)
        id_path = str(self.buy_cfg.get("id_path") or "id")
        phone_path = str(self.buy_cfg.get("phone_path") or "phone")
        order_id = _deep(data, id_path)
        phone = _deep(data, phone_path)
        if not order_id or not phone:
            raise SmsError(f"custom_http SMS buy missing id/phone: {redact(data)}")
        return SmsOrder(id=str(order_id), phone=_norm_phone(str(phone)), provider=self.name)

    def status(self, order: SmsOrder) -> tuple[str, str, str]:
        mapping = {"id": order.id, "phone": order.phone}
        data = self._exec(self.status_cfg, mapping)
        status_path = str(self.status_cfg.get("status_path") or "status")
        code_path = str(self.status_cfg.get("code_path") or "code")
        text_path = str(self.status_cfg.get("text_path") or "text")
        raw_state = str(_deep(data, status_path) or "wait").lower()
        ok_values = {str(x).lower() for x in (self.status_cfg.get("ok_values") or ["ok", "received", "ready"])}
        cancel_values = {str(x).lower() for x in (self.status_cfg.get("cancel_values") or ["cancel", "cancelled", "expired"])}
        if raw_state in ok_values:
            code = str(_deep(data, code_path) or "")
            text = str(_deep(data, text_path) or code)
            return "ok", code, text
        if raw_state in cancel_values:
            return "cancel", "", ""
        return "wait", "", ""

    def cancel(self, order: SmsOrder) -> None:
        if self.cancel_cfg:
            self._exec(self.cancel_cfg, {"id": order.id, "phone": order.phone})

    def finish(self, order: SmsOrder) -> None:
        if self.finish_cfg:
            self._exec(self.finish_cfg, {"id": order.id, "phone": order.phone})


SMS_PROVIDERS: dict[str, type[SmsProvider]] = {
    "mock": MockSmsProvider,
    "herosms": HeroSmsProvider,
    "sms_activate": HeroSmsProvider,  # legacy alias; SMS-Activate shut down Dec 2025 -> HeroSMS
    "smsactivate": HeroSmsProvider,
    "sms_man": SmsManProvider,
    "smsman": SmsManProvider,
    "tiger_sms": TigerSmsProvider,
    "tigersms": TigerSmsProvider,
    "grizzlysms": GrizzlySmsProvider,
    "grizzly": GrizzlySmsProvider,
    "vak_sms": VakSmsProvider,
    "vaksms": VakSmsProvider,
    "5sim": FiveSimProvider,
    "fivesim": FiveSimProvider,
    "smspool": SmsPoolProvider,
    "custom_http": CustomHttpSmsProvider,
    "custom": CustomHttpSmsProvider,
}


def make_sms_provider(settings: Settings, spec: Any = None) -> SmsProvider:
    cfg = settings.provider_inline("sms", spec)
    type_name = str(cfg.get("type") or cfg.get("_name") or "").lower()
    cls = SMS_PROVIDERS.get(type_name)
    if not cls:
        raise ConfigError(
            f"Unknown SMS provider {type_name!r}. Available: {', '.join(sorted(SMS_PROVIDERS))}"
        )
    provider = cls(cfg)
    provider.settings = settings
    return provider
