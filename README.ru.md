<p align="center">
  <img src="assets/social-preview.png" alt="Autoreg — автоматизация регистрации аккаунтов для AI-агентов" width="100%" />
</p>

# Autoreg — автоматизация регистрации и онбординга для AI-агентов

[English](README.md) | **Русский**

[![CI](https://github.com/Ikhdev1/autoreg-agent-skill/actions/workflows/ci.yml/badge.svg)](https://github.com/Ikhdev1/autoreg-agent-skill/actions/workflows/ci.yml)
[![Release](https://img.shields.io/github/v/release/Ikhdev1/autoreg-agent-skill?display_name=tag)](https://github.com/Ikhdev1/autoreg-agent-skill/releases/latest)
[![License: MIT](https://img.shields.io/github/license/Ikhdev1/autoreg-agent-skill)](LICENSE)
[![Python 3.10+](https://img.shields.io/badge/python-3.10%2B-blue.svg)](pyproject.toml)
[![MCP Ready](https://img.shields.io/badge/MCP-stdio%20server-10B981.svg)](scripts/autoreg_mcp.py)
[![GitHub stars](https://img.shields.io/github/stars/Ikhdev1/autoreg-agent-skill?style=social)](https://github.com/Ikhdev1/autoreg-agent-skill/stargazers)

**Скилл для AI-агентов, stdio MCP-сервер и Python CLI для повторяемых сценариев регистрации, онбординга и создания тестовых QA-аккаунтов.**

Autoreg превращает процесс регистрации на сервисе в многоразовый YAML-адаптер. Инструмент подходит для AI-агентов (**Claude Code**, **Cursor**, **Codex**, **Antigravity**) и QA-автоматизации: он объединяет работу через браузеры и HTTP, подтверждение по почте и SMS, постоянные профили, прокси и шифрованное хранение учётных данных в изолированном каталоге проекта.

[Последний релиз (v2.0.0)](https://github.com/Ikhdev1/autoreg-agent-skill/releases/latest) · [Скилл (`SKILL.md`)](SKILL.md) · [JSON Schema](schemas/adapter.schema.json) · [Бенчмарки](evals/README.md) · [История изменений](CHANGELOG.md) · [Обсуждения](https://github.com/Ikhdev1/autoreg-agent-skill/discussions)

<p align="center">
  <img src="assets/demo.gif" alt="Демо Autoreg v2.0.0 в терминале" width="90%" />
</p>

## Архитектура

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

## Чем Autoreg v2.0 лучше самописных скриптов и аналогов

| Возможность | Обычный Playwright / скрипты | Autoreg (`v2.0.0`) |
|---|---|---|
| **Разведка и схема** | Ручной разбор DOM; нет валидации YAML | `recon` (auth-стек, sitekey, ARIA-снапшот) + **Draft 2020-12 JSON Schema** (`autoreg schema` + автодополнение VS Code/Cursor) |
| **Устойчивость селекторов** | Ломается при любом редизайне | **Zero-LLM ARIA self-healing** + кэш `selector_cache.json` (опциональный LLM fallback) |
| **Движки и антидетект** | Один драйвер | `auto` / `patchright` / `camoucat` (`camoufox`) / `cloakbrowser` / `invisible` / `cdp` / `curl_cffi` HTTP |
| **Почта, SMS и 2FA/Passkeys** | Разрозненный код без MFA | **11 почтовых** (вкл. `agentmail`, `mailcx`, `mailpit`), **9 SMS-провайдеров**, **`totp`** (RFC 6238), CDP **virtual Passkeys** |
| **Сессии и шифрование** | Потеря `sessionStorage`; файлы без защиты | **`save_session`/`restore_session`** (`storageState` + `sessionStorage`) в шифрованной SQLite + **`autoreg key rotate`** |
| **Отчёты и DX для агентов** | Сырой stderr | Авто **`report.html`**, `--trace retain-on-failure` (`trace.zip`), **`autoreg proxy fpcheck`** (JA4), **`autoreg skill install`**, **10-tool MCP (`2026-07-28`)** |

## Возможности

- **Анализ регистрации:** изучение форм, элементов управления, запросов и признаков защиты; формирование отчёта и заготовки YAML-адаптера.
- **Работа через браузер и HTTP:** интерактивные сценарии на Patchright, Playwright, **Camoucat** (преемник Camoufox с автоматическим fallback), опциональных `cloakbrowser` (`0.8.1+`), `invisible_playwright` (`79.x`), внешнем **`--engine cdp`** (`AUTOREG_CDP_URL` для Lightpanda/Obscura/Steel/удалённых API) и `curl_cffi` (`>=0.17.1`) для протокольных сценариев.
- **Подтверждение почты:** получение кодов и ссылок через Voidash, TigrMail, **AgentMail** (`agentmail`), **Mail.cx** (`mailcx`), **Mailpit** (`mailpit`, локальная QA-замена MailHog), mail.tm, mail.gw, IMAP, Outlook Graph, Cloudflare Workers или настраиваемый HTTP-провайдер (NFKC + арабско-индийские/CJK OTP, разворот SafeLinks, повторы при HTTP 429/5xx).
- **2FA / TOTP и Passkeys:** нативный шаг `totp` (`pyotp` или pure-stdlib RFC 6238, `otpauth://`, шифрованное хранение, CLI `accounts totp <id>`) и Chromium CDP `passkey_setup` (`WebAuthn.addVirtualAuthenticator`).
- **Zero-LLM ARIA self-healing и шифрованные сессии:** восстановление сломанных селекторов по ARIA-дереву + `selector_cache.json`; `save_session`/`restore_session` сохраняют `storageState` + `sessionStorage` в SQLite, плюс атомарная ротация ключа **`autoreg key rotate`**.
- **Наблюдаемость и DX:** автономный dark-mode **`report.html`** на каждый батч (`autoreg report <run_id>`), Playwright `--trace retain-on-failure` (`trace.zip`), **`autoreg proxy fpcheck`** (JA4/JA3N/Akamai HTTP/2), Draft 2020-12 **`autoreg schema`** и установка одной командой **`autoreg skill install --target agents|claude|cursor|codex|all`**.
- **Подтверждение по SMS:** встроенные шаги `sms_buy` / `sms_code` для HeroSMS (`hero-sms.com`), `sms_man`, `tiger_sms`, `grizzlysms`, `vak_sms`, 5sim, SMSPool и `custom_http` с поддержкой `max_price` и автоотменой заказа при сбое. *(SMS-Activate и DaisySMS закрылись.)*
- **Постоянный контекст аккаунта:** отдельный профиль браузера, ящик и назначенный прокси для каждого аккаунта; повторное использование этого контекста при повторных попытках.
- **Отложенное подтверждение:** сохранение аккаунта со статусом `pending`, затем восстановление его зашифрованной почтовой сессии в отдельном процессе `verify` без пропуска писем, пришедших между запусками.
- **Интеграции CAPTCHA:** подключение 2captcha, YesCaptcha, CapSolver, CapMonster Cloud, Anti-Captcha, универсального `createtask` (NoCaptchaAI / NextCaptcha / EzCaptcha / CapBypass), локальных сервисов или ручного прохождения в браузерном и протокольном режимах. Vision и распознавание речи используют отдельно настроенные API моделей.
- **Инструменты взаимодействия:** действия по селекторам, ввод с нативными событиями, раздельные поля OTP, управление мышью через CDP и клики по скриншоту.
- **Шифрованное хранение:** защита паролей, учётных данных прокси и почтовых сессий с помощью Fernet в SQLite; экспорт аккаунтов в JSON, CSV или JSONL.
- **Диагностика:** проверка окружения, журнал выполнения, снимки состояния при сбоях, проверка согласованности отпечатка браузера и локальный сервер для сквозных тестов.

В репозитории находятся **11 шаблонов адаптеров** (включая `totp-2fa-signup.yaml` и `better-auth-email.yaml`), **14 справочных материалов**, **JSON Schema Draft 2020-12** (`schemas/adapter.schema.json`) и **локальные бенчмарки** (`evals/README.md`).

## Установка

Требуются **Python 3.10+** (протестировано на **3.12** и **3.13**) и браузер, установленный для выбранного движка. Docker не нужен.

### Установка из Git

```bash
git clone https://github.com/Ikhdev1/autoreg-agent-skill.git "$HOME/.agents/skills/autoreg"
python -m pip install -r "$HOME/.agents/skills/autoreg/requirements.txt"
python -m patchright install chromium
```

### Установка из ZIP релиза

Скачайте `autoreg-agent-skill-2.0.0.zip` из [релиза v2.0.0](https://github.com/Ikhdev1/autoreg-agent-skill/releases/tag/v2.0.0). В архиве находится корневая папка `autoreg/`. Распакуйте её в каталог скиллов вашего агента (или запустите `python scripts/autoreg.py skill install --target all`).

Затем установите Python-зависимости и выбранный браузер командами выше. В релизе также находится `SHA256SUMS.txt` для проверки контрольной суммы архива.

Для Windows PowerShell:

```powershell
Expand-Archive .\autoreg-agent-skill-2.0.0.zip -DestinationPath "$env:USERPROFILE\.agents\skills"
python -m pip install -r "$env:USERPROFILE\.agents\skills\autoreg\requirements.txt"
python -m patchright install chromium
```

`SKILL.md` — точка входа для агентов с поддержкой локальных скиллов. В других клиентах настройте путь поиска скиллов или загрузите этот файл напрямую. После установки начните новую сессию агента.

### Дополнительные движки

`camoucat` (преемник `camoufox`), `cloakbrowser` и `invisible_playwright` устанавливаются отдельно во избежание конфликтов зависимостей:

```bash
python -m pip install "camoucat[geoip]" && python -m camoucat fetch
python -m pip install cloakbrowser
python -m pip install invisible-playwright && python -m invisible_playwright fetch
```

Выберите их явно через `--engine camoucat`, `--engine cloakbrowser`, `--engine invisible` или `--engine cdp` (`AUTOREG_CDP_URL=ws://127.0.0.1:9222`). В обычном режиме `auto` приоритет отдаётся Patchright; адаптеры с `stealth: true` предпочитают `camoucat` / `camoufox`, если он доступен (далее `cloakbrowser`, `invisible`, `patchright`, `playwright`).

## Быстрый старт

Запускайте команды из каталога проекта, в котором будут храниться данные регистрации:

```bash
AUTOREG="$HOME/.agents/skills/autoreg/scripts/autoreg.py"

python "$AUTOREG" --home . init
python "$AUTOREG" --home . doctor
python "$AUTOREG" --home . recon https://target.example/signup
```

Изучите созданный отчёт и заготовку адаптера, затем настройте необходимые провайдеры почты, прокси, CAPTCHA или моделей. Готовый адаптер храните в `.autoreg/adapters/`.

```bash
python "$AUTOREG" --home . run .autoreg/adapters/target.yaml --count 1 --headed
python "$AUTOREG" --home . verify .autoreg/adapters/target.yaml --account 1
```

Префикс команд для Windows PowerShell:

```powershell
$AUTOREG = "$env:USERPROFILE\.agents\skills\autoreg\scripts\autoreg.py"
python $AUTOREG --home . doctor
```

`--home` принимает каталог проекта или его папку `.autoreg/`. Параметр `--json` включает машиночитаемый вывод и может находиться до или после подкоманды. Сообщения о ходе выполнения направляются в stderr.

## Команды

| Команда | Назначение |
|---|---|
| `init` | Создать данные проекта, конфигурацию по умолчанию, ключ шифрования и шаблоны адаптеров. |
| `doctor` | Проверить зависимости, движки, конфигурацию, хранилище и балансы (`--check-balances`). |
| `recon URL` | Снять состояние страницы (`--interactive` для многошаговых форм), определить auth-стек/sitekey и создать шаблон. |
| `run ADAPTER` | Выполнить адаптер с настройками числа аккаунтов, параллельности, движка, прокси, `--max-failures` и переменных. |
| `verify ADAPTER` | Повторно проверить один аккаунт или выбранную группу с использованием сохранённого контекста. |
| `accounts list/show/export/delete` | Просмотреть, экспортировать (`--status`, `--secrets`) или удалить записи аккаунтов. |
| `runs list` / `stats` | Просмотреть историю запусков, процент успеха и статистику ошибок по типам. |
| `profile new/list/show/delete/fpcheck` | Управлять профилями браузера и проверять согласованность отпечатка. |
| `adapters validate PATH` | Проверить указанный адаптер; `--all` проверяет доступные шаблоны. |
| `mail test --provider NAME` | Проверить доступ к почте; `--wait` включает получение кода. |
| `sms test --provider NAME` | Проверить баланс SMS-провайдера, купить номер или дождаться SMS-кода. |
| `proxy check [URL \| --pool]` | Проверить выходной IP прокси (с HTTPS-фоллбеком) или весь пул / `pool_file`. |
| `selftest` | Проверить регистрацию, OTP, подтверждение и хранилище на локальном тестовом сервисе. |

Полный список параметров команды доступен через `--help`.

### Режим MCP-сервера

Autoreg включает stdio MCP-сервер без внешних зависимостей ([scripts/autoreg_mcp.py](scripts/autoreg_mcp.py)) с инструментами `autoreg_doctor`, `autoreg_init`, `autoreg_recon`, `autoreg_adapters_validate`, `autoreg_run`, `autoreg_verify` и `autoreg_accounts`:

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

## Данные проекта и отложенная проверка

Код скилла отделён от данных проекта. Рабочие данные находятся в `<project>/.autoreg/`: база, ключ шифрования, профили, журнал выполнения и сохранённые снимки.

Параметр `mail.defer: true` пропускает немедленное подтверждение и сохраняет аккаунт со статусом `pending`. При последующем запуске `verify` из зашифрованного хранилища восстанавливаются исходная конфигурация почты, токен, метаданные и набор исключённых ID писем. Новый ящик вместо прежнего не создаётся.

Восстановленные сессии и аккаунты со статусом `pending` не обновляют набор исключённых писем автоматически. Явный шаг `mail_arm` позволяет зафиксировать новый набор перед запросом следующего письма. Сохранение почтовой сессии не продлевает срок хранения ящика у провайдера или срок действия токена.

Подробнее: [двухфазная регистрация и подтверждение](references/two-phase.md) и [почтовые провайдеры](references/mail.md).

## Структура репозитория

```text
autoreg/
  SKILL.md                  Порядок работы и инструкции для агента
  assets/adapters/          Девять многоразовых шаблонов адаптеров
  references/               Справочники по адаптерам, почте, прокси, CAPTCHA и сценариям
  scripts/autoreg.py        Точка входа CLI
  scripts/autoreg_mcp.py    Stdio MCP-сервер без внешних зависимостей
  scripts/autoreg_pkg/      Движок выполнения и интеграции провайдеров
  scripts/mock_site.py      Локальный тестовый сервис
  tests/                    Модульные и браузерные/HTTP-интеграционные тесты
```

## Проверка работы

Подтверждённый набор проверок — **84 модульных и 12 сквозных тестов** (плюс 2 E2E-теста для Camoucat/Camoufox при наличии скачанного браузера; всего 14 E2E-тестов). Бенчмарки — в [`evals/README.md`](evals/README.md) (`10/10` мультиязычных OTP, `4/4` zero-LLM ARIA self-heal, `11/11` адаптеров, `3/3` RFC 6238 TOTP, `6,416` Fernet ops/s).

```bash
cd ~/.agents/skills/autoreg
python -m unittest discover -s tests -p "test_core.py" -v
python -m unittest discover -s tests -p "test_e2e.py" -v
```

Полная локальная проверка через CLI:

```bash
python scripts/autoreg.py --home /tmp/autoreg-selftest selftest --engine patchright
```

Встроенные тесты не подтверждают совместимость со всеми сторонними сервисами. Для новой цели нужны адаптер, доступ к необходимым провайдерам и фактический прогон регистрации с подтверждением. Модели vision и распознавания речи, подписки провайдеров и браузерные бинарные файлы в ZIP не включены.

## Учётные данные и локальные файлы

- Храните ключи провайдеров в переменных окружения или локальном `.env`, а не в адаптерах, добавленных в Git.
- Ключ `.autoreg/key` расшифровывает базу аккаунтов. Храните его вместе с защищённой резервной копией; не добавляйте ключ и базу в репозиторий.
- Экспорт аккаунтов не включает учётные данные почтового ящика. Для экспорта пароля требуется явный параметр `accounts export --secrets`.
- Автоматические логи OTP и извлечения значений сообщают об их наличии, а не выводят сами коды, темы писем или извлечённые учётные данные. Явная команда `mail test --wait` возвращает запрошенный код.
- Профили браузера, HAR, сохранённый HTML и скриншоты — локальные рабочие данные. Шифрование базы не распространяется на эти файлы.
- Локальные данные, учётные данные и кэш исключены из репозитория. Shell-скрипты сохраняют окончания строк LF при клонировании в Windows.
- Адаптеры могут выполнять Python-hooks; проверяйте внешние адаптеры перед запуском.

## Лицензия и автор

Распространяется под лицензией [MIT](LICENSE). Запросы на адаптеры, идеи и вопросы принимаются в [GitHub Discussions](https://github.com/Ikhdev1/autoreg-agent-skill/discussions) и через [Contributing Guide](CONTRIBUTING.md).

Проект создан и поддерживается **[@ikhdev](https://t.me/ikhdev)**.
