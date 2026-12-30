"""Proxy parsing, per-account sticky selection and exit-geo probing."""
from __future__ import annotations

import hashlib
import random
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterable
from urllib.parse import quote, unquote, urlparse

import requests

from .util import AutoregError, redact

PROXY_SCHEMES = {"http", "https", "socks5", "socks5h"}


class ProxyError(AutoregError):
    pass


@dataclass(frozen=True)
class Proxy:
    raw: str
    scheme: str
    host: str
    port: int
    username: str | None = None
    password: str | None = None

    @property
    def server(self) -> str:
        return f"{self.scheme}://{self.host}:{self.port}"

    @property
    def authenticated_url(self) -> str:
        if self.username:
            cred = quote(self.username, safe="")
            if self.password:
                cred += ":" + quote(self.password, safe="")
            return f"{self.scheme}://{cred}@{self.host}:{self.port}"
        return self.server

    def playwright(self) -> dict[str, str]:
        out = {"server": self.server}
        if self.username:
            out["username"] = self.username
        if self.password:
            out["password"] = self.password
        return out

    @property
    def remote_dns_url(self) -> str:
        """Use socks5h:// for HTTP clients so DNS resolves through the proxy."""
        scheme = "socks5h" if self.scheme == "socks5" else self.scheme
        if self.username:
            cred = quote(self.username, safe="")
            if self.password:
                cred += ":" + quote(self.password, safe="")
            return f"{scheme}://{cred}@{self.host}:{self.port}"
        return f"{scheme}://{self.host}:{self.port}"

    def requests(self) -> dict[str, str]:
        url = self.remote_dns_url
        return {"http": url, "https": url}

    def safe(self) -> str:
        return f"{self.scheme}://{self.host}:{self.port}" + (" (auth)" if self.username else "")

    def __str__(self) -> str:  # never leak credentials through accidental f-strings
        return self.safe()


def parse_proxy(value: str | None) -> Proxy | None:
    if value is None:
        return None
    raw = str(value).strip()
    if not raw or raw.lower() in {"direct", "none", "off", "0"}:
        return None
    # Common provider format: host:port:user:pass
    if "://" not in raw and raw.count(":") == 3:
        host, port, user, password = raw.split(":", 3)
        raw = f"http://{quote(user, safe='')}:{quote(password, safe='')}@{host}:{port}"
    if "://" not in raw:
        raw = "http://" + raw
    parsed = urlparse(raw)
    scheme = parsed.scheme.lower()
    if scheme not in PROXY_SCHEMES:
        raise ProxyError(f"Unsupported proxy scheme {scheme!r} (use http/https/socks5)")
    if not parsed.hostname or not parsed.port:
        raise ProxyError(f"Proxy must include host and port: {value!r}")
    return Proxy(
        raw=raw, scheme=scheme, host=parsed.hostname, port=int(parsed.port),
        username=unquote(parsed.username) if parsed.username else None,
        password=unquote(parsed.password) if parsed.password else None,
    )


def parse_pool(values: Iterable[str] | None) -> list[Proxy]:
    out: list[Proxy] = []
    seen: set[tuple[str, int, str | None]] = set()
    for value in values or []:
        proxy = parse_proxy(value)
        if not proxy:
            continue
        key = (proxy.host, proxy.port, proxy.username)
        if key not in seen:
            seen.add(key)
            out.append(proxy)
    return out


def requests_proxies(proxy: Proxy | None) -> dict[str, str] | None:
    return proxy.requests() if proxy else None


def _probe_ip_api(proxy: Proxy | None, timeout: float) -> dict[str, Any]:
    fields = "status,message,country,countryCode,regionName,city,timezone,isp,org,as,query"
    url = f"http://ip-api.com/json/?fields={fields}"
    response = requests.get(url, proxies=requests_proxies(proxy), timeout=timeout)
    response.raise_for_status()
    data = response.json()
    if data.get("status") != "success":
        raise ProxyError(f"ip-api returned {data.get('message', data)}")
    return {
        "ip": data.get("query"),
        "country": data.get("country"),
        "country_code": data.get("countryCode"),
        "region": data.get("regionName"),
        "city": data.get("city"),
        "timezone": data.get("timezone"),
        "isp": data.get("isp"),
        "org": data.get("org"),
        "as": data.get("as"),
        "proxy": proxy.safe() if proxy else "direct",
    }


def _probe_ipwho(proxy: Proxy | None, timeout: float) -> dict[str, Any]:
    response = requests.get("https://ipwho.is/", proxies=requests_proxies(proxy), timeout=timeout)
    response.raise_for_status()
    data = response.json()
    if not data.get("success", False):
        raise ProxyError(f"ipwho.is returned {data.get('message', data)}")
    tz = data.get("timezone") or {}
    conn = data.get("connection") or {}
    return {
        "ip": data.get("ip"),
        "country": data.get("country"),
        "country_code": data.get("country_code"),
        "region": data.get("region"),
        "city": data.get("city"),
        "timezone": tz.get("id") if isinstance(tz, dict) else tz,
        "isp": conn.get("isp") if isinstance(conn, dict) else None,
        "org": conn.get("org") if isinstance(conn, dict) else None,
        "as": f"AS{conn['asn']}" if isinstance(conn, dict) and conn.get("asn") else None,
        "proxy": proxy.safe() if proxy else "direct",
    }


def _probe_ipinfo_lite(proxy: Proxy | None, timeout: float) -> dict[str, Any]:
    import os
    token = os.getenv("IPINFO_TOKEN", "").strip()
    if not token:
        raise ProxyError("IPINFO_TOKEN not set")
    response = requests.get(
        f"https://api.ipinfo.io/lite/me",
        params={"token": token},
        proxies=requests_proxies(proxy),
        timeout=timeout,
    )
    response.raise_for_status()
    data = response.json()
    return {
        "ip": data.get("ip"),
        "country": data.get("country"),
        "country_code": data.get("country_code"),
        "region": None,
        "city": None,
        "timezone": None,
        "isp": data.get("as_name"),
        "org": data.get("as_domain"),
        "as": data.get("asn"),
        "proxy": proxy.safe() if proxy else "direct",
    }


def probe(proxy: Proxy | None, *, timeout: float = 12.0) -> dict[str, Any]:
    """Return exit IP geo (HTTPS-first to avoid plaintext proxy-IP leakage)."""
    last: Exception | None = None
    for fn in (_probe_ipwho, _probe_ipinfo_lite, _probe_ip_api):
        try:
            return fn(proxy, timeout)
        except Exception as exc:
            last = exc
    raise ProxyError(f"Proxy probe failed via {proxy or 'direct'}: {redact(last)}") from last


def tls_fingerprint(proxy: Proxy | None = None, *, impersonate: str = "chrome",
                    timeout: float = 15.0) -> dict[str, Any]:
    """Probe JA4/JA3N/Akamai HTTP/2 fingerprint through the given proxy."""
    try:
        from curl_cffi import requests as curl_requests
        session_kwargs: dict[str, Any] = {}
        if impersonate and impersonate not in {"none", "off"}:
            session_kwargs["impersonate"] = impersonate
        proxies = requests_proxies(proxy)
        if proxies:
            session_kwargs["proxies"] = proxies
        getter = lambda url: curl_requests.get(url, timeout=timeout, **session_kwargs)
        client = f"curl_cffi ({impersonate})"
    except Exception:
        proxies = requests_proxies(proxy)
        getter = lambda url: requests.get(url, proxies=proxies, timeout=timeout)
        client = "requests"

    last: Exception | None = None
    for url in ("https://tls.peet.ws/api/all", "https://tls.browserleaks.com/json"):
        try:
            resp = getter(url)
            if resp.status_code >= 400:
                raise ProxyError(f"HTTP {resp.status_code} from {url}")
            data = resp.json() or {}
            tls = data.get("tls") or {}
            http2 = data.get("http2") or {}
            return {
                "source": url,
                "client": client,
                "proxy": proxy.safe() if proxy else "direct",
                "ip": data.get("ip"),
                "tls_version": tls.get("version") or data.get("tls_version"),
                "ja3_hash": tls.get("ja3_hash") or data.get("ja3_hash"),
                "ja3n_hash": tls.get("ja3n_hash") or data.get("ja3n_hash"),
                "ja4": tls.get("ja4") or data.get("ja4"),
                "akamai_h2": http2.get("akamai_fingerprint_hash") or data.get("akamai_hash"),
                "user_agent": data.get("user_agent"),
            }
        except Exception as exc:
            last = exc
    raise ProxyError(f"TLS fingerprint check failed via {proxy or 'direct'}: {redact(last)}") from last


class ProxyPool:
    """Sticky-by-key selection with health tracking."""

    def __init__(self, proxies: Iterable[Proxy], strategy: str = "per_account",
                 *, probe_on_pick: bool = False):
        self.proxies = list(proxies)
        self.strategy = strategy if strategy in {"per_account", "per_attempt", "round_robin"} else "per_account"
        self.probe_on_pick = probe_on_pick
        self._lock = threading.Lock()
        self._counter = 0
        self._health: dict[str, dict[str, Any]] = {}
        self._geo: dict[str, dict[str, Any]] = {}

    def __bool__(self) -> bool:
        return bool(self.proxies)

    def __len__(self) -> int:
        return len(self.proxies)

    def _healthy(self, proxy: Proxy) -> bool:
        state = self._health.get(proxy.safe())
        return not state or state.get("ok", True)

    def pick(self, key: str) -> Proxy | None:
        if not self.proxies:
            return None
        with self._lock:
            if self.strategy == "per_attempt":
                candidates = [p for p in self.proxies if self._healthy(p)] or self.proxies
                return random.choice(candidates)
            if self.strategy == "round_robin":
                self._counter += 1
                start = self._counter % len(self.proxies)
            else:
                start = int(hashlib.sha256(key.encode()).hexdigest()[:8], 16) % len(self.proxies)
            for offset in range(len(self.proxies)):
                proxy = self.proxies[(start + offset) % len(self.proxies)]
                if self._healthy(proxy):
                    return proxy
            return self.proxies[start]

    def probe(self, proxy: Proxy | None, *, force: bool = False) -> dict[str, Any]:
        if proxy is None:
            try:
                return probe(None)
            except ProxyError:
                return {"proxy": "direct"}
        key = proxy.safe()
        with self._lock:
            cached = self._geo.get(key)
        if cached and not force:
            return cached
        try:
            geo = probe(proxy)
            with self._lock:
                self._geo[key] = geo
                self._health[key] = {"ok": True, "checked_at": int(time.time())}
            return geo
        except ProxyError:
            with self._lock:
                self._health[key] = {"ok": False, "checked_at": int(time.time())}
            raise

    def mark_bad(self, proxy: Proxy, reason: str = "") -> None:
        with self._lock:
            self._health[proxy.safe()] = {"ok": False, "reason": redact(reason),
                                          "checked_at": int(time.time())}

    def mark_good(self, proxy: Proxy) -> None:
        with self._lock:
            self._health[proxy.safe()] = {"ok": True, "checked_at": int(time.time())}

    def health(self) -> dict[str, Any]:
        return dict(self._health)


def _load_pool_file(settings: Any, raw_path: str) -> list[str]:
    candidate = Path(str(raw_path)).expanduser()
    if not candidate.is_absolute():
        home = getattr(getattr(settings, "paths", None), "home", None) or getattr(settings, "home", None)
        if home is not None:
            for base in (Path(home), Path(home).parent):
                resolved = base / candidate
                if resolved.is_file():
                    candidate = resolved
                    break
    if not candidate.is_file():
        return []
    lines: list[str] = []
    for line in candidate.read_text(encoding="utf-8", errors="replace").splitlines():
        line = line.strip()
        if line and not line.startswith("#"):
            lines.append(line)
    return lines


def check_pool(pool: ProxyPool, *, timeout: float = 12.0) -> list[dict[str, Any]]:
    """Probe every proxy in the pool and update its health state."""
    results: list[dict[str, Any]] = []
    for proxy in pool.proxies:
        started = time.monotonic()
        try:
            geo = probe(proxy, timeout=timeout)
            latency_ms = int((time.monotonic() - started) * 1000)
            pool.mark_good(proxy)
            results.append({
                "proxy": proxy.safe(),
                "ok": True,
                "latency_ms": latency_ms,
                "ip": geo.get("ip"),
                "country_code": geo.get("country_code"),
                "timezone": geo.get("timezone"),
            })
        except ProxyError as exc:
            latency_ms = int((time.monotonic() - started) * 1000)
            pool.mark_bad(proxy, str(exc))
            results.append({
                "proxy": proxy.safe(),
                "ok": False,
                "latency_ms": latency_ms,
                "error": redact(exc),
            })
    return results


def pool_from_settings(settings: Any, override: str | None = None) -> ProxyPool:
    strategy = str(settings.get("proxy.strategy", "per_account"))
    if override:
        values = [override]
    else:
        default = settings.get("proxy.default", "direct")
        pool = settings.get("proxy.pool", []) or []
        values = list(pool)
        pool_file = settings.get("proxy.pool_file")
        if pool_file:
            values.extend(_load_pool_file(settings, str(pool_file)))
        if default and default != "direct":
            values.insert(0, default)
    return ProxyPool(parse_pool(values), strategy)
