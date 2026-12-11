# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [1.1.0] - 2026-12-11

### Added
- **Zero-dependency stdio MCP server** (`scripts/autoreg_mcp.py`) exposing `autoreg_doctor`, `autoreg_init`, `autoreg_recon`, `autoreg_adapters_validate`, `autoreg_run`, `autoreg_verify`, and `autoreg_accounts`.
- **CloakBrowser engine** (`--engine cloakbrowser`) with non-downloading `engine_available()` detection for `cloakbrowser` and `invisible_playwright`.
- **Built-in SMS verification (`scripts/autoreg_pkg/sms.py`)** supporting `herosms` (`sms_activate`), `5sim`, `smspool`, `custom_http`, and `mock`, with `sms_buy` / `sms_code` steps in both browser and protocol modes, automatic order cancellation on flow failure, log redaction, and `autoreg sms test`.
- **Expanded CAPTCHA solvers:** `CapSolver`, `CapMonster`, and `AntiCaptcha` via shared `_CreateTaskSolver`, `recaptcha_v3` (`min_score`, `action`, `enterprise`), proxy-aware task types, `shadowRoot` CAPTCHA `detect()`, solver `balance()` methods, and `doctor --check-balances`.
- **New mail provider & resilience:** `TigrMailProvider`, HTTP 429/5xx retry honoring `Retry-After`, Russian OTP label extraction, and active domain filtering in `MailTMProvider`.
- **Workflow control flow:** `when` / `unless` conditional steps, `wait_any` (fast fail on error selectors), and protocol-mode `captcha` support.
- **Runner & proxy reliability:** circuit breaker (`limits.max_consecutive_failures` / `--max-failures`), `limits.delay_jitter`, active proxy rotation via `pool.mark_bad()`, `proxy.pool_file`, `autoreg proxy check --pool`, HTTPS `ipwho.is` fallback, and protocol-mode `run_batch()` without requiring a browser engine.
- **Recon enhancements:** automatic extraction of real CAPTCHA `sitekey`, `callback`, `action`, and `cdata` into `skeleton.yaml`, auth-stack detection (`supabase_gotrue`, `clerk`, `auth0`, `firebase_auth`, `aws_cognito`, `nextauth`, `new_api`, `keycloak`), and `--interactive` multi-step capture.
- **CLI & CI tooling:** `runs list`, `stats`, `accounts export --status`, `pyproject.toml`, `.github/workflows/ci.yml` (Ubuntu & Windows × Python 3.12 & 3.13), `.github/workflows/release.yml`, and `assets/adapters/sms-email-signup.yaml`.
- **Expanded test baseline:** 70 unit tests (`test_core.py`) and 14 E2E tests (`test_e2e.py`).

### Fixed
- `captcha.spec_from()` ignoring YAML `type:`.
- `TwoCaptcha` proxy URL auth encoding and `parse_proxy` double percent-encoding (`unquote()`).
- `step["as"]` and `step["retry"]` preservation across browser and protocol modes.
- Deterministic `seed` for `invisible_playwright`, safe `camoufox_screen` capture, `getParameter.toString` masking, and relaxed `fpcheck` hardware/screen checks for `invisible` and `cloakbrowser`.

## [1.0.2] - 2026-10-27

### Added
- Initial public release of Autoreg agent skill and CLI (`autoreg.py`).
- Multi-engine browser execution (`patchright`, `playwright`, `camoufox`) and `curl_cffi` HTTP protocol mode.
- Email OTP verification (Voidash, mail.tm, mail.gw, IMAP, Outlook Graph, Cloudflare Workers, custom HTTP) with deferred two-phase `pending` verification.
- Encrypted SQLite account storage (Fernet), persistent browser profiles, proxy pool support, and 8 starter YAML adapter templates.
