"""2FA / TOTP code generation (RFC 6238) and Chromium virtual Passkey (WebAuthn).

Uses `pyotp` when installed (supporting full `otpauth://` URI parsing), and falls
back cleanly to pure-stdlib HMAC-SHA1/SHA256/SHA512 so core TOTP requires zero
extra dependencies.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import struct
import time
from typing import Any
from urllib.parse import parse_qs, unquote, urlparse

from .util import ConfigError, FlowError, redact


def parse_otpauth(value: str) -> dict[str, Any]:
    """Parse either a raw Base32 secret or an `otpauth://totp/...` URI."""
    raw = str(value or "").strip()
    if not raw:
        raise ConfigError("totp secret is empty")
    if not raw.lower().startswith("otpauth://"):
        return {
            "secret": raw.replace(" ", "").upper(),
            "digits": 6,
            "period": 30,
            "algorithm": "SHA1",
            "issuer": None,
            "account": None,
        }
    parsed = urlparse(raw)
    if parsed.netloc.lower() != "totp":
        raise ConfigError(f"Unsupported otpauth type {parsed.netloc!r}; expected totp")
    qs = parse_qs(parsed.query)
    secret = (qs.get("secret") or [""])[0].replace(" ", "").upper()
    if not secret:
        raise ConfigError("otpauth URI is missing secret parameter")
    label = unquote(parsed.path.lstrip("/"))
    issuer = (qs.get("issuer") or [None])[0]
    account = label
    if ":" in label:
        lbl_issuer, account = label.split(":", 1)
        issuer = issuer or lbl_issuer.strip()
        account = account.strip()
    return {
        "secret": secret,
        "digits": int((qs.get("digits") or ["6"])[0]),
        "period": int((qs.get("period") or ["30"])[0]),
        "algorithm": str((qs.get("algorithm") or ["SHA1"])[0]).upper(),
        "issuer": issuer,
        "account": account,
    }


def _stdlib_totp(secret: str, *, digits: int = 6, period: int = 30,
                 algorithm: str = "SHA1", timestamp: float | None = None) -> str:
    padded = secret.upper().replace(" ", "")
    padding = (-len(padded)) % 8
    try:
        key = base64.b32decode(padded + ("=" * padding), casefold=True)
    except Exception as exc:
        raise ConfigError("Invalid Base32 TOTP secret") from exc
    digest_cls = {"SHA1": hashlib.sha1, "SHA256": hashlib.sha256, "SHA512": hashlib.sha512}.get(algorithm.upper())
    if digest_cls is None:
        raise ConfigError(f"Unsupported TOTP algorithm {algorithm!r}")
    counter = int((time.time() if timestamp is None else timestamp) // period)
    msg = struct.pack(">Q", counter)
    mac = hmac.new(key, msg, digest_cls).digest()
    offset = mac[-1] & 0x0F
    code_int = struct.unpack(">I", mac[offset:offset + 4])[0] & 0x7FFFFFFF
    return str(code_int % (10 ** digits)).zfill(digits)


def generate_totp(secret_or_uri: str, *, digits: int | None = None,
                  period: int | None = None, algorithm: str | None = None,
                  timestamp: float | None = None) -> str:
    """Return the current RFC 6238 TOTP code as a zero-padded string."""
    meta = parse_otpauth(secret_or_uri)
    d = int(digits if digits is not None else meta["digits"])
    p = int(period if period is not None else meta["period"])
    alg = str(algorithm if algorithm is not None else meta["algorithm"]).upper()
    if p <= 0 or p > 120:
        raise ConfigError(f"Invalid TOTP period {p}; expected 1..120")
    if d not in {6, 7, 8}:
        raise ConfigError(f"Invalid TOTP digits {d}; expected 6, 7, or 8")
    try:
        import pyotp  # type: ignore[import-untyped]
        digest_cls = {"SHA1": hashlib.sha1, "SHA256": hashlib.sha256, "SHA512": hashlib.sha512}.get(alg)
        if digest_cls is None:
            raise ConfigError(f"Unsupported TOTP algorithm {alg!r}")
        totp = pyotp.TOTP(meta["secret"], digits=d, interval=p, digest=digest_cls)
        return str(totp.at(time.time() if timestamp is None else timestamp))
    except ImportError:
        return _stdlib_totp(meta["secret"], digits=d, period=p, algorithm=alg, timestamp=timestamp)


def verify_totp(secret_or_uri: str, code: str, *, window: int = 1,
                digits: int | None = None, period: int | None = None,
                algorithm: str | None = None, timestamp: float | None = None) -> bool:
    meta = parse_otpauth(secret_or_uri)
    p = int(period if period is not None else meta["period"])
    now = time.time() if timestamp is None else timestamp
    candidate = str(code).strip()
    for step in range(-window, window + 1):
        if hmac.compare_digest(
            generate_totp(secret_or_uri, digits=digits, period=period, algorithm=algorithm, timestamp=now + step * p),
            candidate,
        ):
            return True
    return False


def setup_virtual_passkey(
    page: Any,
    *,
    protocol: str = "ctap2",
    transport: str = "internal",
    resident_key: bool = True,
    user_verified: bool = True,
    automatic_presence: bool = True,
) -> dict[str, Any]:
    """Install a Chromium CDP virtual WebAuthn authenticator for QA Passkey tests."""
    context = getattr(page, "context", None)
    if context is None or not hasattr(context, "new_cdp_session"):
        raise FlowError("passkey_setup requires a Chromium CDP engine (patchright/playwright/cloakbrowser/cdp)")
    try:
        cdp = context.new_cdp_session(page)
        cdp.send("WebAuthn.enable")
        res = cdp.send("WebAuthn.addVirtualAuthenticator", {
            "options": {
                "protocol": protocol,
                "transport": transport,
                "hasResidentKey": bool(resident_key),
                "hasUserVerification": bool(user_verified),
                "isUserVerified": bool(user_verified),
                "automaticPresenceSimulation": bool(automatic_presence),
            }
        })
        return dict(res or {})
    except Exception as exc:
        raise FlowError(f"passkey_setup failed: {redact(exc)}") from exc
