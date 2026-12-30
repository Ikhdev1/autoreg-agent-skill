#!/usr/bin/env python3
"""Reproducible local benchmark suite for Autoreg v2.0.0 core subsystems."""
from __future__ import annotations

import json
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from autoreg_pkg.flow import load_adapter  # noqa: E402
from autoreg_pkg.mail import extract_code  # noqa: E402
from autoreg_pkg.selfheal import extract_hints, parse_aria_snapshot, rank_candidates  # noqa: E402
from autoreg_pkg.store import Store  # noqa: E402
from autoreg_pkg.config import Settings  # noqa: E402
from autoreg_pkg.totp import generate_totp  # noqa: E402


def bench_otp() -> dict:
    cases = [
        ("Your verification code is 482910", "482910"),
        ("<p>Code: <b>7F3K9Q</b></p>", "7F3K9Q"),
        ("Your code is 123 456.", "123456"),
        ("Ваш код подтверждения: 904321", "904321"),
        ("您的验证码是482910", "482910"),
        ("認証コード: 774411", "774411"),
        ("인증번호 665522", "665522"),
        ("رمز التحقق: ٤٨٢٩١٠", "482910"),
        ("Order shipped on 2026-12-31", None),
        ("Invoice #000000 generated", None),
    ]
    t0 = time.perf_counter()
    hits = sum(1 for text, want in cases if extract_code(text)[0] == want)
    ms = (time.perf_counter() - t0) * 1000
    return {"passed": hits, "total": len(cases), "accuracy": round(hits / len(cases), 4), "ms": round(ms, 2)}


def bench_selfheal() -> dict:
    snap = """
- document:
  - heading "Create your account"
  - textbox "Work email address" [ref=e1]
  - textbox "Choose a password" [ref=e2]
  - checkbox "Accept terms of service" [ref=e3]
  - button "Continue with email" [ref=e4]
  - link "Already have an account?" [ref=e5]
"""
    cases = [
        ("fill", "#old-email-input", {"heal_hint": "email"}, "Work email address"),
        ("fill", ".pwd-v1", {"heal_hint": "password"}, "Choose a password"),
        ("click", "#btn-submit-old", {"heal_hint": "continue email"}, "Continue with email"),
        ("check", "#tos-legacy", {"heal_hint": "terms"}, "Accept terms of service"),
    ]
    t0 = time.perf_counter()
    cands = parse_aria_snapshot(snap)
    hits = 0
    for action, target, params, want in cases:
        ranked = rank_candidates(cands, action=action, hints=extract_hints(target, params))
        if ranked and ranked[0][1].name == want:
            hits += 1
    ms = (time.perf_counter() - t0) * 1000
    return {"passed": hits, "total": len(cases), "accuracy": round(hits / len(cases), 4), "ms": round(ms, 2)}


def bench_adapters() -> dict:
    paths = sorted((ROOT / "assets" / "adapters").glob("*.yaml"))
    t0 = time.perf_counter()
    ok = 0
    for p in paths:
        load_adapter(p)
        ok += 1
    ms = (time.perf_counter() - t0) * 1000
    return {"passed": ok, "total": len(paths), "ms": round(ms, 2)}


def bench_totp_rfc6238() -> dict:
    # RFC 6238 test vector for SHA1 secret "12345678901234567890" (base32: GEZDGNBVGY3TQOJQGEZDGNBVGY3TQOJQ)
    secret = "GEZDGNBVGY3TQOJQGEZDGNBVGY3TQOJQ"
    vectors = [(59, "94287082"), (1111111109, "07081804"), (1234567890, "89005924")]
    hits = sum(1 for ts, want in vectors if generate_totp(secret, digits=8, timestamp=ts) == want)
    return {"passed": hits, "total": len(vectors), "accuracy": round(hits / len(vectors), 4)}


def bench_store_crypto() -> dict:
    n = 100
    with tempfile.TemporaryDirectory() as tmp:
        store = Store(Settings(home=Path(tmp)))
        try:
            t0 = time.perf_counter()
            for i in range(n):
                store.upsert_account(service="bench", email=f"u{i}@bench.test", password=f"pw-{i}", status="verified")
            dt = time.perf_counter() - t0
            return {"records": n, "ms": round(dt * 1000, 1), "ops_per_sec": round(n / max(dt, 1e-6), 1)}
        finally:
            store.close()


def main() -> int:
    results = {
        "otp_multilingual": bench_otp(),
        "selfheal_aria": bench_selfheal(),
        "adapters_validate": bench_adapters(),
        "totp_rfc6238": bench_totp_rfc6238(),
        "store_fernet_writes": bench_store_crypto(),
    }
    print(json.dumps(results, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
