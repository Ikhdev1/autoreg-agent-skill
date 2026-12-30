# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [2.0.0] - 2026-12-31

### Added
- **Zero-LLM ARIA Self-Healing Selector Engine (`scripts/autoreg_pkg/selfheal.py`):** on selector failure, replays cached healed locators from `<home>/selector_cache.json` or deterministically scores live Playwright YAML ARIA snapshots (`role`/`name` + hint affinity), with opt-in LLM fallback (`self_heal: {llm: true}`).
- **2FA / TOTP & Virtual Passkeys (`scripts/autoreg_pkg/totp.py`):** native `totp` step (uses `pyotp` with pure-stdlib RFC 6238 HMAC-SHA1/256/512 fallback, `otpauth://` parsing, strict log redaction), `accounts totp <id>` live code + expiry CLI, and Chromium CDP `passkey_setup` (`WebAuthn.addVirtualAuthenticator`).
- **Encrypted Browser Session Persistence (`save_session` / `restore_session`):** stores Playwright `storage_state()` + `window.sessionStorage` encrypted in SQLite (`session_state_enc`), plus `totp_secret_enc` and atomic **`autoreg key rotate`**.
- **Standalone Dark-Mode HTML Reports (`scripts/autoreg_pkg/report.py`) & Playwright Tracing:** auto-emits XSS-escaped, secret-redacted `report.html` per batch (`autoreg report <run_id>`) and supports `--trace off|on|retain-on-failure` (`trace.zip`).
- **Canonical JSON Schema Draft 2020-12 (`scripts/autoreg_pkg/schema.py` + `schemas/adapter.schema.json` + `.vscode/settings.json`):** `autoreg schema` CLI + VS Code/Cursor autocomplete and `# yaml-language-server: $schema=...` headers in recon skeletons.
- **Next-Gen Email & Proxy TLS Diagnostics:** built-in **`agentmail`** (`api.agentmail.to/v0`) and **`mailcx`** (`api.mail.cx/v1` with HTTP 204 handling), `.txt` (`email----password`) account export, and **`autoreg proxy fpcheck`** (JA4 / JA3N / Akamai HTTP/2 probe via `tls.peet.ws` / `tls.browserleaks.com`).
- **One-Command Multi-Agent Installer (`autoreg skill install --target agents|claude|cursor|codex|all`)** and **10-tool MCP server** (`+autoreg_schema`, `+autoreg_report`, `+autoreg_proxy_check`).
- **Benchmarks, Demo & Templates:** animated terminal demo (`assets/demo.gif`), reproducible benchmark suite (`evals/bench_core.py`, `evals/README.md`: 10/10 multilingual OTP, 4/4 ARIA self-heal, 11/11 adapters, 3/3 RFC 6238 TOTP, 6,416 Fernet ops/s), and 2 new templates (`totp-2fa-signup.yaml`, `better-auth-email.yaml`).
- **Expanded test baseline:** **84 unit tests** (`test_core.py`) + **14 E2E tests** (`test_e2e.py`).

## [1.2.0] - 2026-12-31

### Added
- **Camoucat support (`--engine camoucat`)** with automatic fallback to legacy `camoufox`, plus `CAMOUCAT_INSTALL_DIR` / `CAMOUFOX_INSTALL_DIR` lookup and `camoucat.fingerprints` restoration.
- **Generic `--engine cdp` (`AUTOREG_CDP_URL`)** via `connect_over_cdp` for Lightpanda, Obscura, Steel Browser, Browserless, AliasMode, DonutBrowser, and commercial anti-detect Local APIs.
- **Expanded SMS-Activate-compatible family (`SMSActivateCompatibleProvider`)**: `sms_man`, `tiger_sms`, `grizzlysms`, `vak_sms` alongside `herosms`, with optional `max_price` (`maxPrice`).
- **Mailpit local QA email provider (`mailpit`)**, Arabic-Indic & CJK/Arabic OTP extraction (`NFKC` + digit folding + lookarounds), and SafeLinks / redirect tracking URL unwrapping (`unwrap_tracking_url()`).
- **Generic `createtask` CAPTCHA solver** (`base` + `key`) for any CapSolver/Anti-Captcha-compatible JSON endpoint (e.g. NoCaptchaAI, NextCaptcha, EzCaptcha, CapBypass).
- **2026 Recon signatures & ARIA snapshots:** `cloudflare_turnstile_cn`, `geetest_v4`, `friendly_captcha`, `altcha`, `aws_waf`, `better_auth`, `workos`, `kinde`, `supertokens`, `authentik`, `zitadel`, and compact `BrowserSession.aria_snapshot()`.
- **MCP Spec `2026-07-28` alignment** in zero-dependency `scripts/autoreg_mcp.py`: protocol version negotiation, `readOnlyHint` annotations, and `structuredContent` responses.
- **Registry manifests & container:** `server.json` (Official MCP Registry schema `2025-12-11`), `glama.json`, `smithery.yaml`, reference `Dockerfile`, and `agentskills.io` frontmatter fields in `SKILL.md`.
- **Expanded test baseline:** **78 unit tests** (`test_core.py`) + **14 E2E tests** (`test_e2e.py`).

### Fixed
- **CloakBrowser 0.8.1 (Chromium 159) breaking change:** removed deprecated `viewport` kwarg from `launch_persistent_context()`; switched to `--window-size=W,H` and `geoip=True` when proxied.
- **invisible-playwright 79.67.0 strict timezone validation:** omits forced `timezone` when proxied without explicit `geo` so `invisible_core` auto-derives a valid zone from egress IP.
- **Proxy privacy & DNS leaks:** `proxy.probe()` is now **HTTPS-first** (`ipwho.is` → `ipinfo.io` Lite if `IPINFO_TOKEN` is set → `ip-api.com` fallback); `Proxy.requests()` uses `socks5h://` for remote DNS; Chromium proxy args add `--disable-quic`.
- **Security & CI upgrades:** bumped floors to `curl_cffi>=0.17.1` (CVE-2026-33752), `cryptography>=51.0.1` (skips broken `51.0.0`), `PyYAML>=6.0.5` (CVE-2026-142207), `requests>=2.34.2`; migrated `pyproject.toml` to PEP 639 (`license-files`, `setuptools>=77`) and made `camoucat`/`cloakbrowser`/`invisible-playwright` optional extras to avoid peer conflicts; upgraded GitHub Actions workflows to **Node 24** (`actions/checkout@v7`, `actions/setup-python@v7`).
- **Provider docs cleanup:** flagged permanently shut-down **SMS-Activate** (Dec 2025) and **DaisySMS** (Mar 2026), dead **1secmail** / **tempcoda**, abandoned **MailHog**, and **Smartproxy → Decodo** rebrand; documented Microsoft Graph OAuth2 deadline (Jan 2027).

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
