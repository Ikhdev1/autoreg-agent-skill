# Local Benchmarks (`evals/bench_core.py`)

Measured locally on **Python 3.12 / Windows** via `python evals/bench_core.py` (2026-12-31):

| Benchmark | Result | Latency / Throughput |
|---|---|---|
| Multilingual OTP extraction (EN/RU/ZH/JA/KO/AR/HTML + false-positives) | **10 / 10 (100%)** | `0.94 ms` |
| Zero-LLM ARIA self-healing selector ranking | **4 / 4 (100%)** | `0.18 ms` |
| Bundled YAML adapter validation | **11 / 11 (100%)** | `79.79 ms` |
| RFC 6238 TOTP test vectors (SHA-1, 8 digits) | **3 / 3 (100%)** | stdlib / `pyotp` |
| Fernet-encrypted SQLite account writes (100 rows) | **100 / 100** | `15.6 ms` (`6,416 ops/s`) |

Run locally:

```bash
python evals/bench_core.py
```

These benchmarks measure core local subsystems only and do not represent live third-party site success rates.
