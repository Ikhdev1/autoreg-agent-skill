# Provider catalog and selection

The point is not to try every link. Pick the cheapest provider that gives the
target what it validates: an API inbox, a real mailbox, a non-VoIP number, or a
clean exit IP.

Status notes are from the operator's October 2026 chat/repos. Treat them as
leads, not guarantees; test before a batch.

## First-pass stack

1. **Mail:** Voidash or mail.tm for a disposable inbox; **Mailpit** (`mailpit`,
   replacing abandoned MailHog) for local CI/QA; Gmail `+alias`/catch-all or
   SimpleLogin/addy.io when disposable domains are blocked; IMAP/Outlook Graph
   (Basic Auth retired!) when the account must survive; `tigrmail` for QA-grade
   delivery.
2. **Browser:** protocol/`curl_cffi` (`>=0.17.1`) if no JS; **Camoucat**
   (formerly Camoufox), **CloakBrowser** (`0.8.1`), or `invisible_playwright`
   (`79.x`, `--engine invisible`) for fingerprint-sensitive pages; Patchright/Playwright
   for normal forms; `--engine cdp` (`AUTOREG_CDP_URL`) for Lightpanda/Obscura/Steel/remote APIs.
3. **Proxy:** one sticky residential exit per account; HTTPS-first probe
   (`ipwho.is` → `ipinfo.io` Lite → `ip-api.com` fallback) + `socks5h://` remote DNS
   for HTTP clients. Free lists only after validation against the target.
4. **Captcha:** try `empty` on New-API forks; then 2captcha/YesCaptcha/CapSolver/
   CapMonster/Anti-Captcha/`createtask` (NoCaptchaAI, NextCaptcha, EzCaptcha)/local;
   managed Cloudflare → real browser + one headed pass.
5. **SMS:** only if recon shows a phone field. Use built-in `herosms`/`sms_man`/
   `tiger_sms`/`grizzlysms`/`vak_sms`/`5sim`/`smspool`/`custom_http` via `sms_buy`/`sms_code`
   (SMS-Activate & DaisySMS permanently shut down).

## Mail

### API-capable (first choice)

| Provider | Transport | Notes |
|---|---|---|
| `voidash` | REST | `POST /inboxes` → `address` + `session_key`; used by secondno/wispbyte/abliteration/remalt. Built in |
| `mail.tm` | REST | No key; `POST /accounts` → token; rate-limited (~1/min/IP); domain pool small |
| `mail.gw` | REST | Same API as mail.tm; built in as `mailgw` (verify connectivity before relying on it) |
| `tigrmail` | REST | API key from console; `POST /inboxes`, `GET /inboxes/{id}/messages`; QA-grade, no spam filter; built in as `tigrmail` |
| `nonecap` | REST | hCaptcha solver API; `pip install nonecap`; 100 free solves/day on the extension, paid beyond |
| `invisible_playwright_mcp` | MCP | Same stealth Firefox engine; `browser_open/navigate/snapshot/click/type/...` tools; if the agent prefers MCP, use this instead of YAML adapters |
| `cloudflare_temp_email` | REST | Self-hosted Worker; best retention/control; built in |
| `moemail` | REST/self-host | CF-based; configure via `custom_http` or a provider |
| `24email` | WebSocket | ~200 domains; message body via `/media/`; API is WS, use `custom_http`/browser |
| `emailnator` | HTTP + XSRF | Real `@gmail.com` dot aliases; 5k+ pool; flow: GET `/`, cookies, POST `/generate-email` `{"email":["dotGmail"]}`, POST `/message-list`; can be Cloudflare-sensitive |
| `smailpro` | HTTP/paid | Real `@gmail.com` mailboxes; passes disposable checks; paid |
| `anymessage` | REST/paid | Gmail/Outlook pools; cancel order on failure for refund |
| `mailsac` | REST/key | Good API; free tier limited; use `custom_http` |
| `mailinator` | REST/key | Public inboxes are widely blocked; paid domain/API |
| `dropmail.me` | GraphQL | Live inbox; parse via `custom_http`/browser |
| `1sec.email` | REST + SSE | Modern keyless successor concept (24h RAM inboxes, OTP extraction, MCP); use `custom_http` |
| `mail.cx` | REST + SSE | Implicit mailboxes + long-polling (`wait=25`); use `custom_http` |
| `mailpit` | REST | Local QA/CI SMTP + HTTP API (`127.0.0.1:8025`); drop-in replacement for abandoned MailHog. Built in |
| `1secmail` | REST | **Dead (HTTP 403)**; do not use |

### Aliases and real mailboxes

| Method | Notes |
|---|---|
| Gmail `username+tag@gmail.com` | All mail lands in one inbox; IMAP App Password; Google anti-fraud ~20–30 regs/hour, rotate IP. Some sites reject `+` |
| Gmail dot trick | `a.b@gmail.com` = `ab@gmail.com`; canonicalized by Gmail, so it does not create a new identity at the provider. Use only where the target does not normalize |
| Own domain + Cloudflare Email Routing | `*@yourdomain` → one inbox; free; needs a domain and MX/Email Routing setup |
| SimpleLogin / addy.io | Alias forwarding; addy.io has a generous free tier; self-host possible |
| ImprovMX / 33mail / spamgourmet / erine.email | Forwarding/alias services; useful when disposable domains are blocked |
| IMAP providers (mail.ru, rambler.ru, yandex.ru, aol.com) | No SMS at signup (captcha instead); IMAP works; Yandex anti-spam is aggressive |
| gmx.com | IMAP, but signup may require SMS |

Our `imap` provider supports Gmail `+alias`, catch-all and recipient-header
search. `create: false` marks an existing mailbox for deferred verify.

### Web-only inboxes

These are useful as a fallback through a real browser, not as a first API:

`yopmail.com` (8d TTL), `temp-mail.org`, `temp-mail.io`, `dropmail.me`,
`emailfake.com`, `emailnator.com`, `mohmal.com`, `tempail.com`, `getnada.com`,
`inboxkitten.com`, `mailinator.com`, `burnermail.io`, `fakemail.net`,
`tempmail.plus`, `mail.td`, `mailpoof.com`, `trash-mail.com`, `temp-mails.com`,
`emaildrop.io`, `temporarymail.com`, `generator.email`, `mailsac.com`,
`tempr.email`, `atomicmail.io`, `emailondeck.com`, `crazymailing.com`,
`tempmail100.com`, `tempmail.ninja`, `boomlify.com`, `tempmail.dev`,
`internxt.com/temporary-email`, AdGuard Temp Mail, `tempmailo.com`,
`incognitomail.com`, `tempmail365.com`, `mail7.io`, `spamgourmet.com`,
`byom.de/trashmails`, `altmails.com`, `mailnesia.com`, `dispostable.com`,
`one-off.email`, `getnada.com`, `33mail.com`, `erine.email`.

If a target rejects a disposable domain deterministically, switch to
Gmail/catch-all; do not burn attempts on more disposable names.

## SMS

Full catalog and API notes: `references/sms.md`.

| Tier | Services | Use |
|---|---|---|
| Paid/API | HeroSMS, 5SIM, SMSPool, PVACodes, PVAPins, NumberOTP, SMS-Man, Tiger SMS, OnlineSIM | Automation; choose country/operator; cancel on failure |
| Non-VoIP US | Textverified, SMSPinVerify, FoxSIMs, Buru | Targets that filter VoIP |
| Rental | Groovl, SMSSir, Virtty, ASMS, SMS7, Freeje | Multiple codes / long-lived numbers |
| Free public | 2nd-no, sms24.me, quackr, receive-sms-free, temp-number, goinsms, sms-online, 7sim, and the rest of the 21-service list in `sms.md` | Low-risk targets; numbers are public, codes may be stale |
| Telegram bots | @ReceiveSMSRobot, @KupitNomerBot, @receive_robot, @timeofsms_bot | Manual fallback |

Rules: one number per account, never reuse; pass the target's country/operator;
if the target rejects VoIP, use a non-VoIP service; cancel/refund on every
failure branch.

## Proxy

### Sources

- Free lists: ProxyScrape, proxifly, TheSpeedX, monosans, Geonode, IPWay trials,
  Webshare free, Oracle Free Tier, WARP→SOCKS5. Validate before use.
- Residential: **Decodo** (formerly Smartproxy), NodeMaven, Bright Data, IPRoyal,
  ProxyLane, RapidProxy, IPWay. Prefer sticky sessions per account and `socks5h://` remote DNS.
- Datacenter proxies fail by IP reputation, not by browser patch. For
  fingerprint-sensitive targets, use residential.

### Tooling

| Tool | Role |
|---|---|
| Proxy Workbench | Validate a list against your actual target, rank, export TXT/CSV/JSON/Clash/sing-box |
| mubeng | HTTP pool with live rotation |
| GoProxy | HTTP/HTTPS/SOCKS5/SS server, balancing |
| Hysteria | Censorship-resistant SOCKS5/HTTP tunnel |
| SpoofDPI / graftcp / vopono | DPI bypass / per-process proxy / VPN namespace |
| headscale / Firezone | Self-hosted mesh/zero-trust VPN |
| MyIP | IP/leak/blacklist diagnostics |

Our engine has `proxy check`, `proxy.pool`, `per_account`, `health_check`,
`required`, and `align_geo`. Free lists are acceptable only after a target-
specific check; do not put unvalidated proxies into a batch.

## Browser engines (Oct 2026 benchmark)

From the operator's 7-tool × 31 Cloudflare-target run:

| Engine | Result | Notes |
|---|---|---|
| invisible_playwright | 5/5 detection suites | Firefox fork, C++ fingerprint engine, humanized input, persistent profile. First-class in this pack |
| nodriver | 28 OK / 0 blocked | System Chrome, direct CDP; async API; detected but not integrated (persistent-context flow is Playwright-shaped) |
| CloakBrowser | 26 OK | Patched Chromium (`--engine cloakbrowser`); ~562 MB binary download; built in (optional install) |
| curl_cffi | 26 OK | No browser; TLS/JA3 impersonation |
| Patchright | 25 OK | Playwright drop-in; can fail Turnstile |
| Camoufox | 25 OK | Gecko fingerprint; our stealth default |
| vanilla Playwright | 24 OK | Useful when Patchright breaks a widget |

Practical: use `curl_cffi` for no-JS, Camoufox for fingerprint-sensitive,
Patchright/Playwright for normal forms; install CloakBrowser/nodriver only if the
target resists the built-ins. See `references/fingerprints.md`.

## Status notes

- `pointgpt-farm`: chat update 22.10.2026 says the autoreg stopped working
  ("авторег не ворк уже"). Treat the repo as a pattern source, not a live tool.
- `SMS-Activate` (`sms-activate.org/.io/.ru/.ae`): **permanently shut down** in Dec 2025; use `herosms` (`hero-sms.com`).
- `DaisySMS`: **permanently shut down** on Mar 26, 2026; use Textverified API v2 for US non-VoIP.
- `1secmail`: **dead (HTTP 403)**; `tempcoda`: **dead**; `MailHog`: **unmaintained** (use `mailpit`).
- `Smartproxy`: rebranded to **Decodo**; `Camoufox`: rebranded to **Camoucat** (`daijro/camoucat`).
- Gmail `+alias`: ~20–30 signups/hour per Google anti-fraud; rotate IP.
- Disposable domains burn fast. A catch-all domain or a real mailbox is more
  durable than chasing new temp-mail names.
- Free public SMS numbers are public; codes may be consumed by someone else.
  Never use them for Telegram/OpenAI (the pools are banned).
