<p align="center">
  <img src="assets/social-preview.png" alt="Autoreg — Account Registration Automation for AI Agents" width="100%" />
</p>

# Autoreg — Account Registration & Onboarding Automation for AI Agents

**English** | [Русский](README.ru.md)

[![CI](https://github.com/Ikhdev1/autoreg-agent-skill/actions/workflows/ci.yml/badge.svg)](https://github.com/Ikhdev1/autoreg-agent-skill/actions/workflows/ci.yml)
[![Release](https://img.shields.io/github/v/release/Ikhdev1/autoreg-agent-skill?display_name=tag)](https://github.com/Ikhdev1/autoreg-agent-skill/releases/latest)
[![License: MIT](https://img.shields.io/github/license/Ikhdev1/autoreg-agent-skill)](LICENSE)
[![Python 3.10+](https://img.shields.io/badge/python-3.10%2B-blue.svg)](pyproject.toml)
[![MCP Ready](https://img.shields.io/badge/MCP-stdio%20server-10B981.svg)](scripts/autoreg_mcp.py)
[![GitHub stars](https://img.shields.io/github/stars/Ikhdev1/autoreg-agent-skill?style=social)](https://github.com/Ikhdev1/autoreg-agent-skill/stargazers)

**An agent skill, stdio MCP server, and Python CLI for repeatable signup, onboarding, and QA test-account provisioning workflows.**

Autoreg turns any service's registration and onboarding flow into a reusable YAML adapter. Designed for AI coding agents (**Claude Code**, **Cursor**, **Codex**, **Antigravity**) and QA automation teams, it combines multi-engine browser & HTTP execution, email/SMS OTP verification, persistent profiles, proxy routing, and encrypted credential storage in one workspace-isolated workflow.

[Latest Release (v2.0.0)](https://github.com/Ikhdev1/autoreg-agent-skill/releases/latest) · [Agent Skill (`SKILL.md`)](SKILL.md) · [JSON Schema](schemas/adapter.schema.json) · [Benchmarks](evals/README.md) · [Changelog](CHANGELOG.md) · [Discussions](https://github.com/Ikhdev1/autoreg-agent-skill/discussions)

<p align="center">
  <img src="assets/demo.gif" alt="Autoreg v2.0.0 terminal workflow demo" width="90%" />
</p>

## Architecture

```mermaid
flowchart LR
  Agent["AI Agent / CLI / MCP (10 tools)"] --> Engine["Autoreg v2 YAML Engine + Self-Heal ARIA"]
  Engine --> Browsers["Patchright · Camoucat · CloakBrowser · CDP · HTTP"]
  Engine --> Verify["Email OTP (11) · SMS (9) · CAPTCHA (6) · TOTP · Passkey"]
  Engine --> Net["Proxy Pool · socks5h · JA4 fpcheck"]
  Browsers --> Store["Encrypted SQLite (Fernet + Key Rotate) + HTML Report / Trace"]
  Verify --> Store
  Net --> Store
```

## Why Autoreg v2.0 vs. Custom Scripts & Alternatives?

| Capability | Plain Playwright / Scripts | Autoreg (`v2.0.0`) |
|---|---|---|
| **Recon & Schema DX** | Manual DOM inspection; no YAML validation | `recon` (auth stacks, sitekeys, ARIA snapshot) + **Draft 2020-12 JSON Schema** (`autoreg schema` + VS Code/Cursor autocomplete) |
| **Selector Resilience** | Breaks on every UI rename | **Zero-LLM ARIA self-healing** + persistent `selector_cache.json` (opt-in LLM fallback) |
| **Browser Engines & Stealth** | Single browser driver | `auto` / `patchright` / `camoucat` (`camoufox`) / `cloakbrowser` / `invisible` / `cdp` / `curl_cffi` HTTP |
| **Email, SMS & 2FA/Passkeys** | Custom glue; no MFA or Passkeys | **11 email providers** (incl. `agentmail`, `mailcx`, `mailpit`), **9 SMS providers**, **`totp`** (RFC 6238), CDP **virtual Passkeys** |
| **Sessions & Encryption** | Lost `sessionStorage`; plaintext files | **`save_session`/`restore_session`** (`storageState` + `sessionStorage`) encrypted in SQLite + **`autoreg key rotate`** |
| **Observability & Agent UX** | Raw stderr logs | Auto **`report.html`**, `--trace retain-on-failure` (`trace.zip`), **`autoreg proxy fpcheck`** (JA4), **`autoreg skill install`**, **10-tool MCP (`2026-07-28`)** |

## Features

- **Registration flow discovery:** inspect forms, controls, requests, and protection signals; generate a report and a starter YAML adapter.
- **Browser and HTTP execution:** run interactive flows with Patchright, Playwright, **Camoucat** (formerly Camoufox, with automatic fallback), optional `cloakbrowser` (`0.8.1+`), `invisible_playwright` (`79.x`), external **`--engine cdp`** (`AUTOREG_CDP_URL` for Lightpanda/Obscura/Steel/remote APIs), or `curl_cffi` (`>=0.17.1`) for protocol workflows.
- **Email verification:** retrieve codes and confirmation links through Voidash, TigrMail, **AgentMail** (`agentmail`), **Mail.cx** (`mailcx`), **Mailpit** (`mailpit`, local QA replacement for MailHog), mail.tm, mail.gw, IMAP, Outlook Graph, Cloudflare Workers, or a configurable HTTP provider (NFKC + Arabic-Indic/CJK OTP extraction, SafeLinks URL unwrapping, HTTP 429/5xx retry).
- **2FA / TOTP & Passkeys:** native `totp` action (`pyotp` or pure-stdlib RFC 6238, `otpauth://` URIs, encrypted storage, `accounts totp <id>` live code CLI) and Chromium CDP `passkey_setup` (`WebAuthn.addVirtualAuthenticator`).
- **Zero-LLM ARIA self-healing & session vault:** recovers broken selectors from live ARIA snapshots + `selector_cache.json`; `save_session`/`restore_session` persist encrypted `storageState` + `sessionStorage` across `verify` runs, with atomic `autoreg key rotate`.
- **Observability & DX:** standalone dark-mode **`report.html`** per batch (`autoreg report <run_id>`), Playwright `--trace retain-on-failure` (`trace.zip`), **`autoreg proxy fpcheck`** (JA4/JA3N/Akamai HTTP/2), Draft 2020-12 **`autoreg schema`**, and one-command **`autoreg skill install --target agents|claude|cursor|codex|all`**.
- **SMS verification:** built-in `sms_buy` / `sms_code` steps for HeroSMS (`hero-sms.com`), `sms_man`, `tiger_sms`, `grizzlysms`, `vak_sms`, 5sim, SMSPool, and `custom_http`, with optional `max_price` and automatic order cancellation on flow failure. *(Note: legacy SMS-Activate & DaisySMS permanently shut down.)*
- **Persistent account context:** associate each account with its browser profile, mailbox, and proxy assignment; reuse that context across retries.
- **Deferred confirmation:** save an account as `pending`, then restore its encrypted mailbox session in a separate `verify` process without excluding messages that arrived in the meantime.
- **CAPTCHA integrations:** connect 2captcha, YesCaptcha, CapSolver, CapMonster Cloud, Anti-Captcha, generic `createtask` (NoCaptchaAI / NextCaptcha / EzCaptcha / CapBypass), local services, or manual handling in both browser and protocol modes. Vision and speech-to-text workflows use separately configured model endpoints.
- **Interaction tools:** selector-based actions, native-style input, segmented OTP fields, CDP mouse controls, and screenshot-based clicks.
- **Encrypted storage:** protect passwords, proxy credentials, and mailbox sessions with Fernet in SQLite; export account records as JSON, CSV, or JSONL.
- **Operational diagnostics:** environment checks, execution records, failure captures, fingerprint consistency checks, and a local end-to-end test server.

The repository includes **11 adapter templates** (including `totp-2fa-signup.yaml` and `better-auth-email.yaml`), **14 reference guides**, a **Draft 2020-12 JSON Schema** (`schemas/adapter.schema.json`), and **local benchmarks** (`evals/README.md`).

## Installation

Requires **Python 3.10+** (tested on **3.12** and **3.13**) and a browser installed for the selected engine. Docker is not required.

### Install from Git

```bash
git clone https://github.com/Ikhdev1/autoreg-agent-skill.git "$HOME/.agents/skills/autoreg"
python -m pip install -r "$HOME/.agents/skills/autoreg/requirements.txt"
python -m patchright install chromium
```

### Install from the release ZIP

Download `autoreg-agent-skill-2.0.0.zip` from the [v2.0.0 release](https://github.com/Ikhdev1/autoreg-agent-skill/releases/tag/v2.0.0). The archive contains a top-level `autoreg/` directory. Extract it into the skill directory used by your agent (or run `python scripts/autoreg.py skill install --target all` to copy into `~/.agents`, `~/.claude`, `~/.cursor`, and `~/.codex`).

Then install the Python dependencies and the selected browser as shown above. Release assets include `SHA256SUMS.txt` for archive verification.

For Windows PowerShell:

```powershell
Expand-Archive .\autoreg-agent-skill-2.0.0.zip -DestinationPath "$env:USERPROFILE\.agents\skills"
python -m pip install -r "$env:USERPROFILE\.agents\skills\autoreg\requirements.txt"
python -m patchright install chromium
```

`SKILL.md` is the entry point for agents that support local skills. For other clients, configure their skill search path or load that file directly. Start a new agent session after installation.

### Optional engines

`camoucat` (formerly `camoufox`), `cloakbrowser`, and `invisible_playwright` are installed separately to avoid peer-dependency conflicts:

```bash
python -m pip install "camoucat[geoip]" && python -m camoucat fetch
python -m pip install cloakbrowser
python -m pip install invisible-playwright && python -m invisible_playwright fetch
```

Select them explicitly with `--engine camoucat`, `--engine cloakbrowser`, `--engine invisible`, or `--engine cdp` (`AUTOREG_CDP_URL=ws://127.0.0.1:9222`). Standard `auto` selection prefers Patchright; adapters with `stealth: true` prefer `camoucat` / `camoufox` when available (falling back to `cloakbrowser`, `invisible`, `patchright`, `playwright`).

## Quick Start

Run these commands from the project directory that will hold the registration state:

```bash
AUTOREG="$HOME/.agents/skills/autoreg/scripts/autoreg.py"

python "$AUTOREG" --home . init
python "$AUTOREG" --home . doctor
python "$AUTOREG" --home . recon https://target.example/signup
```

Review the generated report and adapter skeleton, then configure the required mail, proxy, CAPTCHA, or model providers. Keep the completed adapter in `.autoreg/adapters/`.

```bash
python "$AUTOREG" --home . run .autoreg/adapters/target.yaml --count 1 --headed
python "$AUTOREG" --home . verify .autoreg/adapters/target.yaml --account 1
```

Windows PowerShell command prefix:

```powershell
$AUTOREG = "$env:USERPROFILE\.agents\skills\autoreg\scripts\autoreg.py"
python $AUTOREG --home . doctor
```

`--home` accepts a project directory or its `.autoreg/` directory. `--json` provides machine-readable output and can appear before or after the subcommand. Progress messages go to stderr.

## Commands

| Command | Purpose |
|---|---|
| `init` | Create project state, default configuration, encryption key, and adapter templates. |
| `doctor` | Check dependencies, engines, configuration, storage, and optional `--check-balances`. |
| `recon URL` | Capture a registration page (`--interactive` for multi-step flows), detect auth stack/sitekey, and generate a skeleton. |
| `run ADAPTER` | Execute an adapter with configurable count, concurrency, engine, proxy, `--max-failures`, and runtime variables. |
| `verify ADAPTER` | Recheck one account or a selected group using its stored context. |
| `accounts list/show/export/delete` | Inspect, export (`--status`, `--secrets`), or remove stored account records. |
| `runs list` / `stats` | Inspect run history, success rates, and error breakdown by kind. |
| `profile new/list/show/delete/fpcheck` | Manage browser identities and check fingerprint consistency. |
| `adapters validate PATH` | Validate a specific adapter; use `--all` to check available templates. |
| `mail test --provider NAME` | Check mailbox access; add `--wait` to retrieve a code. |
| `sms test --provider NAME` | Check SMS provider balance, buy a number, or wait for an SMS code. |
| `proxy check [URL \| --pool]` | Inspect a proxy's exit IP (with HTTPS fallback) or check an entire pool / `pool_file`. |
| `selftest` | Exercise registration, OTP, verification, and storage against the local mock service. |

Run a command with `--help` for its full option list.

### MCP Server Mode

Autoreg includes a zero-dependency stdio MCP server (`scripts/autoreg_mcp.py`) exposing `autoreg_doctor`, `autoreg_init`, `autoreg_recon`, `autoreg_adapters_validate`, `autoreg_run`, `autoreg_verify`, and `autoreg_accounts`:

```json
{
  "mcpServers": {
    "autoreg": {
      "command": "python",
      "args": ["/path/to/autoreg/scripts/autoreg_mcp.py"]
    }
  }
}
```

## Project State and Deferred Verification

The skill code and project data are separate. Runtime state is stored in `<project>/.autoreg/`, including the database, encryption key, profiles, execution records, and captures.

Setting `mail.defer: true` skips immediate verification and stores the account as `pending`. A later `verify` process restores the original mailbox configuration, token, metadata, and message-ID baseline from encrypted storage. It does not create a replacement inbox.

Restored sessions and pending accounts do not automatically advance the mailbox baseline. An explicit `mail_arm` step is available when the workflow needs a new baseline before requesting another message. Mailbox persistence does not extend the provider's retention period or token lifetime.

See [Two-phase signup and confirmation](references/two-phase.md) and [Mail providers](references/mail.md).

## Repository Layout

```text
autoreg/
  SKILL.md                  Agent-facing workflow and usage instructions
  assets/adapters/          Nine reusable adapter templates
  references/               Adapter, mail, proxy, CAPTCHA, and workflow guides
  scripts/autoreg.py        CLI entry point
  scripts/autoreg_mcp.py    Zero-dependency stdio MCP server
  scripts/autoreg_pkg/      Execution engine and provider integrations
  scripts/mock_site.py      Local test service
  tests/                    Unit and browser/HTTP integration tests
```

## Verification

The verified test baseline is **84 unit tests and 12 end-to-end tests** (plus 2 Camoucat/Camoufox-specific persistence/geometry E2E tests when fetched; 14 E2E tests total). Benchmarks live in [`evals/README.md`](evals/README.md) (`10/10` multilingual OTP, `4/4` zero-LLM ARIA self-heal, `11/11` adapters, `3/3` RFC 6238 TOTP, `6,416` Fernet ops/s).

```bash
cd ~/.agents/skills/autoreg
python -m unittest discover -s tests -p "test_core.py" -v
python -m unittest discover -s tests -p "test_e2e.py" -v
```

Run a complete local CLI smoke check:

```bash
python scripts/autoreg.py --home /tmp/autoreg-selftest selftest --engine patchright
```

The included tests do not establish compatibility with every third-party service. New targets require an adapter, appropriate provider access, and an observed registration and verification run. Vision and speech-to-text models, provider subscriptions, and browser binaries are not included in the ZIP.

## Credential and Data Handling

- Store provider credentials in environment variables or a local `.env` file, not in committed adapters.
- The Fernet key in `.autoreg/key` decrypts the account database. Keep it with a protected backup; do not commit either file.
- Account exports exclude mailbox credentials. Password export requires the explicit `accounts export --secrets` option.
- Automatic OTP and extraction logs report presence rather than raw codes, email subjects, or extracted credential values. Explicit `mail test --wait` output returns the requested code.
- Browser profiles, HAR files, HTML captures, and screenshots are local runtime data. Database encryption does not encrypt those files.
- The repository excludes local runtime state, credentials, and caches. Shell launchers retain LF line endings across Windows checkouts.
- Adapters can execute Python hooks; review external adapters before running them.

## License & Maintainer

Released under the [MIT License](LICENSE). Contributions are welcome via [Contributing Guide](CONTRIBUTING.md) and [GitHub Discussions](https://github.com/Ikhdev1/autoreg-agent-skill/discussions).

Created and maintained by **[@ikhdev](https://t.me/ikhdev)**.
