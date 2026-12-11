# Contributing to Autoreg

Contributions are welcome — especially new YAML adapter templates, mail/SMS/CAPTCHA provider integrations, recon detectors, and bug fixes.

## Scope & Responsible Use

Autoreg is built for **repeatable signup, onboarding, and QA / E2E test-account provisioning** workflows for developers and AI agents. Please keep adapter templates, documentation, and PRs focused on legitimate testing, staging environments, developer onboarding, and self-hosted/authorized workflows.

## Adding a New YAML Adapter Template

1. Create a template under `assets/adapters/<service-or-stack>.yaml`.
2. Keep placeholders and environment variable references (`${ENV_VAR}`) instead of real secrets, emails, or proxy credentials.
3. Validate all adapters locally:

```bash
python scripts/autoreg.py --home /tmp/autoreg-check adapters validate --all
```

4. Include realistic comments explaining required variables, expected OTP/CAPTCHA configuration, and whether the flow works best in browser or protocol mode.

## Running Tests Locally

Run the unit and E2E suites before opening a pull request:

```bash
python -m unittest discover -s tests -p "test_core.py" -v
python -m unittest discover -s tests -p "test_e2e.py" -v
python scripts/autoreg.py --home /tmp/autoreg-selftest selftest --engine patchright
```

## Hygiene & Code Guidelines

- **Never commit runtime state or secrets:** keep `.autoreg/`, `.env`, `accounts.db`, keys, captures, HAR files, and real credentials out of Git.
- **Keep shell scripts LF-only:** `run.sh` and any `.sh` files must retain Unix `LF` line endings.
- **No personal paths:** avoid machine-specific paths in tests, docs, or adapters.
- **Match existing style:** keep changes focused, cover new behavior with unit tests in `tests/test_core.py` (or `tests/test_e2e.py`), and update `references/` if you add adapter keys or CLI flags.
