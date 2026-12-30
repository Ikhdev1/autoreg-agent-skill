from __future__ import annotations

import json
import sqlite3
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

import requests

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS))

from autoreg_pkg.captcha import CaptchaSpec, _proxy_fields, solve as solve_captcha  # noqa: E402
from autoreg_pkg.config import Settings, resolve_home  # noqa: E402
from autoreg_pkg.flow import FlowContext, load_adapter  # noqa: E402
from autoreg_pkg.identity import (compare_fingerprint, make_profile,  # noqa: E402
                                  init_script, validate_profile)
from autoreg_pkg import mail as mail_module  # noqa: E402
from autoreg_pkg.mail import (ImapProvider, MailProvider, MailTimeout,  # noqa: E402
                              VoidashProvider, extract_code)
from autoreg_pkg.proxy import ProxyError, parse_proxy  # noqa: E402
from autoreg_pkg.store import Store  # noqa: E402
from autoreg_pkg.util import (ConfigError, FlowError, classify_error, deep_get,  # noqa: E402
                              policy_for, redact, render)


class CodeExtractionTest(unittest.TestCase):
    def test_keyword(self):
        self.assertEqual(extract_code("Your verification code is 123456")[0], "123456")

    def test_html(self):
        self.assertEqual(extract_code("<p>Code: <b>654321</b></p>")[0], "654321")

    def test_spaced(self):
        self.assertEqual(extract_code("Your code is 123 456.")[0], "123456")

    def test_year_is_not_a_code(self):
        self.assertIsNone(extract_code("Order shipped on 2026-10-24")[0])

    def test_custom_pattern(self):
        self.assertEqual(extract_code("token=abcdef", r"token=(\w+)")[0], "abcdef")

    def test_pin_keyword(self):
        self.assertEqual(extract_code("Your PIN is 4821")[0], "4821")

    def test_alphanumeric_labeled(self):
        self.assertEqual(extract_code("Your verification code: 7F3K9Q")[0], "7F3K9Q")

    def test_isolated_html_tag(self):
        self.assertEqual(extract_code("<td class='code'>7F3K9Q</td>")[0], "7F3K9Q")

    def test_hex_labeled(self):
        self.assertEqual(extract_code("verification code: 5fde27d1")[0], "5fde27d1")

    def test_iso_timestamp_is_not_a_code(self):
        self.assertIsNone(extract_code("created 2026-08-12T16:25:44.015192Z")[0])

    def test_email_digits_ignored(self):
        self.assertIsNone(extract_code("u123456@example.com", email="u123456@example.com")[0])

    def test_zero_code_rejected(self):
        self.assertIsNone(extract_code("code 000000")[0])


class IdentityTest(unittest.TestCase):
    def test_deterministic(self):
        a = make_profile("seed-1", os_name="windows")
        b = make_profile("seed-1", os_name="windows")
        self.assertEqual(a["screen"], b["screen"])
        self.assertEqual(a["hardware"], b["hardware"])
        self.assertEqual(a["webgl"], b["webgl"])
        self.assertEqual(a["id"], b["id"])

    def test_different_seed(self):
        a = make_profile("seed-1", os_name="windows")
        b = make_profile("seed-2", os_name="windows")
        self.assertNotEqual(a["id"], b["id"])

    def test_valid(self):
        profile = make_profile("valid", os_name="macos")
        self.assertEqual(validate_profile(profile), [])
        self.assertLessEqual(profile["viewport"]["width"], profile["screen"]["width"])
        script = init_script(profile)
        self.assertIn("hardwareConcurrency", script)
        self.assertIn("availHeight", script)

    def test_compare(self):
        profile = make_profile("cmp", os_name="windows")
        actual = {
            "webdriver": False, "platform": profile["platform"],
            "language": profile["locale"], "languages": profile["languages"],
            "timezone": profile["timezone"],
            "hardwareConcurrency": profile["hardware"]["concurrency"],
            "deviceMemory": profile["hardware"]["memory"],
            "screen": {
                "width": profile["screen"]["width"],
                "height": profile["screen"]["height"],
                "availWidth": profile["screen"]["avail_width"],
                "availHeight": profile["screen"]["avail_height"],
            },
            "devicePixelRatio": profile["screen"]["pixel_ratio"],
        }
        self.assertEqual(compare_fingerprint(profile, actual), [])
        actual["timezone"] = "Mars/Olympus"
        self.assertTrue(compare_fingerprint(profile, actual))

    def test_camoufox_compares_effective_screen_without_weakening_checks(self):
        profile = make_profile("normalized-screen", os_name="windows", engine="camoufox")
        profile["camoufox_fp"] = {"screen": {
            "width": 1366, "height": 768, "availWidth": 1366, "availHeight": 768,
        }}
        profile["camoufox_screen"] = {
            "width": 1366, "height": 768, "availWidth": 1366, "availHeight": 728,
        }
        actual = {
            "webdriver": False, "platform": profile["platform"],
            "language": profile["locale"], "timezone": profile["timezone"],
            "screen": dict(profile["camoufox_screen"]),
        }
        self.assertEqual(compare_fingerprint(profile, actual, strict_hardware=False), [])
        for key in ("width", "height", "availWidth", "availHeight"):
            with self.subTest(key=key):
                changed = {**actual, "screen": {**actual["screen"], key: actual["screen"][key] - 1}}
                self.assertEqual(compare_fingerprint(profile, changed, strict_hardware=False),
                                 [f"screen.{key} {changed['screen'][key]} != {actual['screen'][key]}"])

    def test_camoufox_dict_identity_survives_save_load(self):
        from types import ModuleType
        from unittest.mock import Mock, patch
        from autoreg_pkg.identity import camoufox_fingerprint
        from autoreg_pkg.runner import load_profile, save_profile

        backend = ModuleType("camoufox.fingerprints")
        generated = {
            "screen": {"width": 1600, "height": 1200,
                       "availWidth": 1600, "availHeight": 1160},
            "navigator": {"platform": "Win32", "userAgent": "Firefox/156.0"},
            "window": {"screenX": 0, "screenY": 0},
        }
        backend.generate_fingerprint = Mock(return_value=generated)
        profile = make_profile("camoufox-dict", os_name="windows", engine="camoufox")
        with tempfile.TemporaryDirectory() as tmp, patch.dict(
                sys.modules, {"camoufox.fingerprints": backend}):
            settings = Settings(home=Path(tmp))
            camoufox_fingerprint(profile)
            save_profile(settings, profile)
            loaded = load_profile(settings, profile["id"])
            backend.generate_fingerprint.side_effect = AssertionError("Identity regenerated")
            restored = camoufox_fingerprint(loaded)
            self.assertEqual(restored, generated)
            self.assertEqual(camoufox_fingerprint(loaded), generated)

    def test_camoufox_browserforge_identity_survives_save_load(self):
        from dataclasses import asdict, make_dataclass
        from types import ModuleType
        from unittest.mock import Mock, patch
        try:
            from browserforge.fingerprints import (
                Fingerprint, NavigatorFingerprint, ScreenFingerprint, VideoCard,
            )
        except ImportError:
            self.skipTest("BrowserForge is only needed for the legacy Camoufox backend")
        from autoreg_pkg.identity import camoufox_fingerprint, public_profile
        from autoreg_pkg.runner import load_profile, save_profile

        extended_screen = make_dataclass(
            "ExtendedScreen", [("screenY", int, 12)], bases=(ScreenFingerprint,))
        screen = extended_screen(
            availHeight=1040, availWidth=1920, availTop=0, availLeft=0,
            colorDepth=24, height=1080, pixelDepth=24, width=1920,
            devicePixelRatio=1.0, pageXOffset=0, pageYOffset=0,
            innerHeight=900, outerHeight=980, outerWidth=1600, innerWidth=1600,
            screenX=160, clientWidth=1600, clientHeight=900, hasHDR=False,
        )
        navigator = NavigatorFingerprint(
            userAgent="Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:135.0) Gecko/20100101 Firefox/135.0",
            userAgentData={}, doNotTrack=None, appCodeName="Mozilla",
            appName="Netscape", appVersion="5.0 (Windows)",
            oscpu="Windows NT 10.0; Win64; x64", webdriver=False,
            language="en-US", languages=["en-US", "en"], platform="Win32",
            deviceMemory=None, hardwareConcurrency=8, product="Gecko",
            productSub="20100101", vendor="", vendorSub="", maxTouchPoints=0,
            extraProperties={},
        )
        for video_card in (VideoCard(renderer="Test GPU", vendor="Test vendor"), None):
            with self.subTest(video_card=video_card):
                generated = Fingerprint(
                    screen=screen, navigator=navigator, headers={"accept": "text/html"},
                    videoCodecs={}, audioCodecs={}, pluginsData={}, battery=None,
                    videoCard=video_card, multimediaDevices=[], fonts=["Arial"],
                    mockWebRTC=False, slim=False,
                )
                backend = ModuleType("camoufox.fingerprints")
                backend.Fingerprint = Fingerprint
                backend.ExtendedScreen = extended_screen
                backend.generate_fingerprint = Mock(return_value=generated)
                profile = make_profile("camoufox-legacy", os_name="windows", engine="camoufox")
                with tempfile.TemporaryDirectory() as tmp, patch.dict(
                        sys.modules, {"camoufox.fingerprints": backend}):
                    settings = Settings(home=Path(tmp))
                    camoufox_fingerprint(profile)
                    save_profile(settings, profile)
                    loaded = load_profile(settings, profile["id"])
                    self.assertNotIn("camoufox_fp_obj", loaded)
                    json.dumps(public_profile(profile))
                    backend.generate_fingerprint.side_effect = AssertionError("Identity regenerated")
                    restored = camoufox_fingerprint(loaded)
                    self.assertIsInstance(restored, Fingerprint)
                    self.assertIsInstance(restored.screen, extended_screen)
                    self.assertIsInstance(restored.navigator, NavigatorFingerprint)
                    if video_card is not None:
                        self.assertIsInstance(restored.videoCard, VideoCard)
                    self.assertEqual(asdict(restored), asdict(generated))
                    save_profile(settings, loaded)
                    self.assertEqual(load_profile(settings, profile["id"])["camoufox_fp"],
                                     asdict(generated))


class StoreTest(unittest.TestCase):
    def test_encrypted_roundtrip(self):
        with tempfile.TemporaryDirectory() as tmp:
            settings = Settings(home=Path(tmp))
            store = Store(settings)
            try:
                account_id = store.upsert_account(
                    service="svc", email="a@example.com", password="SuperSecret!42",
                    status="verified", profile_id="p_x", proxy="http://h:1",
                    proxy_secret="http://user:pass@h:1",
                )
                self.assertEqual(store.get_password(account_id), "SuperSecret!42")
                self.assertEqual(store.get_proxy(account_id), "http://user:pass@h:1")
                raw = settings.paths.db.read_bytes()
                self.assertNotIn(b"SuperSecret!42", raw)
                self.assertNotIn(b"user:pass", raw)
                store.mark_status(account_id, "invalid", error="boom")
                account = store.get_account(account_id)
                self.assertEqual(account.status, "invalid")
                exported = store.export(Path(tmp) / "out.json")
                rows = json.loads(exported.read_text(encoding="utf-8"))
                self.assertEqual(rows[0]["email"], "a@example.com")
                self.assertNotIn("password", rows[0])
                jsonl = store.export(Path(tmp) / "out.jsonl")
                lines = [json.loads(x) for x in jsonl.read_text(encoding="utf-8").splitlines()]
                self.assertEqual(lines[0]["email"], "a@example.com")
            finally:
                store.close()


class ImapAliasTest(unittest.TestCase):
    def test_gmail_plus_alias(self):
        provider = ImapProvider({
            "host": "imap.gmail.com", "user": "base@gmail.com", "password": "x",
            "alias": {"template": "{user}+{tag}@gmail.com", "tag_prefix": "reg"},
        })
        box = provider.create()
        self.assertTrue(box.address.startswith("base+reg"))
        self.assertTrue(box.address.endswith("@gmail.com"))
        self.assertTrue(provider._search_criteria(box.address).startswith('TO "base+reg'))

    def test_catch_all(self):
        provider = ImapProvider({
            "host": "imap.example.com", "user": "bot@example.com", "password": "x",
            "catch_all": True, "alias_domain": "mail.example.com",
            "alias_prefix": "pk",
        })
        box = provider.create()
        self.assertTrue(box.address.startswith("pkreg"))
        self.assertTrue(box.address.endswith("@mail.example.com"))

    def test_fixed_address(self):
        provider = ImapProvider({
            "host": "imap.example.com", "user": "bot@example.com", "password": "x",
        })
        self.assertEqual(provider.create().address, "bot@example.com")


class VoidashTest(unittest.TestCase):
    def test_create_and_messages(self):
        original = mail_module._http_json

        def fake(method, url, **kwargs):
            if url.endswith("/inboxes"):
                return {"address": "a@voidash.bond", "session_key": "sk"}
            if url.endswith("/messages"):
                return {"messages": [{
                    "id": "m1", "from": "noreply@target.test",
                    "subject": "Your code", "text": "Your code is 123456",
                    "created_at": "2026-10-24T10:00:00Z",
                }]}
            if url.endswith("/messages/m1"):
                return {"text": "Your code is 123456"}
            raise AssertionError(url)

        mail_module._http_json = fake
        try:
            provider = VoidashProvider({})
            box = provider.create()
            self.assertEqual(box.address, "a@voidash.bond")
            self.assertEqual(box.token, "sk")
            messages = provider.messages(box)
            self.assertEqual(len(messages), 1)
            self.assertEqual(messages[0].sender, "noreply@target.test")
            self.assertEqual(extract_code(messages[0].body, email=box.address)[0], "123456")
        finally:
            mail_module._http_json = original


class CaptchaHelperTest(unittest.TestCase):
    def test_proxy_fields(self):
        proxy = parse_proxy("socks5://u:p@1.2.3.4:1080")
        two = _proxy_fields(proxy, two_captcha=True)
        self.assertEqual(two["proxy"], "u:p@1.2.3.4:1080")
        self.assertEqual(two["proxytype"], "SOCKS5")
        self.assertNotIn("proxy_user", two)
        yes = _proxy_fields(proxy, yescaptcha=True)
        self.assertEqual(yes["proxyType"], "socks5")
        self.assertEqual(yes["proxyPort"], 1080)

    def test_empty_provider(self):
        with tempfile.TemporaryDirectory() as tmp:
            settings = Settings(home=Path(tmp))
            self.assertEqual(solve_captcha(settings, CaptchaSpec(provider="empty")), "")


class ErrorPolicyTest(unittest.TestCase):
    def test_classes(self):
        self.assertEqual(classify_error(MailTimeout("no mail")), "mail")
        self.assertEqual(classify_error(ProxyError("dead")), "proxy")
        self.assertEqual(classify_error(FlowError("HTTP 429 too many requests")), "ratelimit")
        self.assertEqual(classify_error(FlowError("Locator.click: waiting for locator('#x')")), "target")
        self.assertEqual(classify_error(FlowError("ConfigError: bad adapter")), "config")
        self.assertEqual(policy_for("blocked"), "stop")
        self.assertEqual(policy_for("target"), "stop")
        self.assertEqual(policy_for("mail"), "retry")
        self.assertEqual(policy_for("ratelimit"), "retry")


class ProxyTest(unittest.TestCase):
    def test_formats(self):
        p = parse_proxy("http://user:pass@1.2.3.4:8080")
        self.assertEqual((p.host, p.port, p.username), ("1.2.3.4", 8080, "user"))
        self.assertEqual(p.playwright()["server"], "http://1.2.3.4:8080")
        q = parse_proxy("1.2.3.4:8080:user:pass")
        self.assertEqual(q.username, "user")
        self.assertIsNone(parse_proxy("direct"))
        self.assertNotIn("pass", str(p))

    def test_redact(self):
        text = redact("Authorization: Bearer abc123 token=xyz password=hunter2")
        self.assertNotIn("abc123", text)
        self.assertNotIn("hunter2", text)


class AdapterTest(unittest.TestCase):
    def test_valid(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "a.yaml"
            path.write_text(
                "name: t\nsteps:\n  - goto: https://example.com\n"
                "  - wait_for: '#x'\n", encoding="utf-8")
            adapter = load_adapter(path)
            self.assertEqual(adapter.name, "t")
            self.assertEqual(adapter.mode, "browser")

    def test_unknown_action(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "bad.yaml"
            path.write_text("name: bad\nsteps:\n  - teleport: now\n", encoding="utf-8")
            with self.assertRaises(Exception):
                load_adapter(path)

    def test_missing_steps(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "bad.yaml"
            path.write_text("name: bad\nsteps: []\n", encoding="utf-8")
            with self.assertRaises(Exception):
                load_adapter(path)


class UtilTest(unittest.TestCase):
    def test_render_and_deep_get(self):
        data = {"a": {"b": [{"c": 7}]}}
        self.assertEqual(deep_get(data, "a.b.0.c"), 7)
        self.assertIsNone(deep_get(data, "a.nope"))
        self.assertEqual(render("{{a}}/{{b}}", {"a": 1, "b": 2}), "1/2")
        self.assertEqual(render("{{a}}", {"a": {"x": 1}}), {"x": 1})
        with self.assertRaises(Exception):
            render("{{missing}}", {})

    def test_home(self):
        self.assertEqual(resolve_home(None).name, ".autoreg")
        self.assertEqual(resolve_home("C:/tmp/project/.autoreg").name, ".autoreg")
        self.assertTrue(str(resolve_home("C:/tmp/project")).endswith(".autoreg"))


class _StaticProvider(MailProvider):
    """Returns a fixed message list; only the snapshot path is exercised."""

    name = "static"

    def __init__(self, messages):
        super().__init__({})
        self.items = list(messages)

    def create(self):
        raise AssertionError("create() must not run for a restored session")

    def messages(self, box):
        return list(self.items)


def _msg(mid: str, body: str) -> mail_module.Message:
    return mail_module.Message(id=mid, sender="no-reply@target.test",
                               subject="Your verification code", body=body)


class MailSessionTest(unittest.TestCase):
    def _session(self) -> mail_module.MailSession:
        return mail_module.MailSession(
            provider_config={"type": "voidash", "base": "https://mail.test/api",
                             "domain": "voidash.bond"},
            mailbox=mail_module.Mailbox(address="a@voidash.bond",
                                        token="fixture-mail-secret",
                                        meta={"base": "https://mail.test/api",
                                              "password": "box-pass"}),
            ignored_ids={"m3", "m1"},
            baseline_armed=True,
        )

    def test_roundtrip(self):
        session = self._session()
        restored = mail_module.MailSession.from_dict(json.loads(json.dumps(session.to_dict())))
        self.assertEqual(restored.provider_config, session.provider_config)
        self.assertEqual(restored.mailbox.address, session.mailbox.address)
        self.assertEqual(restored.mailbox.token, "fixture-mail-secret")
        self.assertEqual(restored.mailbox.meta, session.mailbox.meta)
        self.assertEqual(restored.ignored_ids, {"m1", "m3"})
        self.assertTrue(restored.baseline_armed)
        self.assertEqual(session.to_dict()["ignored_ids"], ["m1", "m3"])

    def test_snapshot_is_detached(self):
        session = self._session()
        payload = session.to_dict()
        payload["provider_config"]["base"] = "https://evil.test"
        self.assertEqual(session.provider_config["base"], "https://mail.test/api")

    def test_invalid_payloads(self):
        good = self._session().to_dict()
        cases = [
            None,
            "not-a-mapping",
            {**good, "version": 99},
            {**good, "provider_config": {}},
            {**good, "provider_config": {"type": 5}},
            {**good, "mailbox": {"address": ""}},
            {**good, "mailbox": {"address": "a@b.c", "token": 7}},
            {**good, "mailbox": {"address": "a@b.c", "meta": []}},
            {**good, "ignored_ids": [1, 2]},
            {**good, "baseline_armed": "yes"},
        ]
        for payload in cases:
            with self.subTest(payload=payload):
                with self.assertRaises(mail_module.MailSessionError):
                    mail_module.MailSession.from_dict(payload)

    def test_resolved_provider_ignores_current_settings(self):
        with tempfile.TemporaryDirectory() as tmp:
            settings = Settings(home=Path(tmp), raw={
                "mail": {"default": "custom_http", "providers": {
                    "custom_http": {"base": "http://127.0.0.1:1",
                                    "headers": {"X-Current-Config": "wrong"}}}}})
            provider = mail_module.make_provider(settings, {
                "type": "custom_http", "base": "https://mail.test/api",
                "headers": {"Authorization": "Bearer saved"},
            }, resolved=True)
            self.assertEqual(provider.base, "https://mail.test/api")
            self.assertEqual(provider.headers, {"Authorization": "Bearer saved"})
            merged = mail_module.make_provider(settings, {
                "type": "custom_http", "headers": {"Authorization": "Bearer saved"},
            })
            self.assertEqual(merged.base, "http://127.0.0.1:1")
            with self.assertRaises(ConfigError):
                mail_module.make_provider(settings, "custom_http", resolved=True)


class MailSessionStoreTest(unittest.TestCase):
    def test_encrypted_roundtrip_and_export(self):
        with tempfile.TemporaryDirectory() as tmp:
            settings = Settings(home=Path(tmp))
            session = MailSessionTest()._session()
            store = Store(settings)
            try:
                account_id = store.upsert_account(
                    service="svc", email="a@voidash.bond", password="SuperSecret!42",
                    status="pending", mail_session=session)
                restored = store.get_mail_session(account_id)
                self.assertEqual(restored.mailbox.token, "fixture-mail-secret")
                self.assertEqual(restored.ignored_ids, {"m1", "m3"})
                raw = settings.paths.db.read_bytes()
                for wal in settings.paths.db.parent.glob("accounts.db-*"):
                    raw += wal.read_bytes()
                self.assertNotIn(b"fixture-mail-secret", raw)
                self.assertNotIn(b"box-pass", raw)

                # An update without a session must not drop the stored one.
                store.upsert_account(service="svc", email="a@voidash.bond",
                                     password="SuperSecret!42", status="pending")
                self.assertEqual(store.get_mail_session(account_id).mailbox.token,
                                 "fixture-mail-secret")

                for suffix in (".json", ".csv", ".jsonl"):
                    exported = store.export(Path(tmp) / f"out{suffix}", include_secrets=True)
                    self.assertNotIn("fixture-mail-secret",
                                     exported.read_text(encoding="utf-8"))
                    self.assertNotIn("box-pass", exported.read_text(encoding="utf-8"))
                    self.assertNotIn("mail_session", exported.read_text(encoding="utf-8"))

                store.set_mail_session(account_id, session.__class__(
                    provider_config=session.provider_config, mailbox=session.mailbox,
                    ignored_ids={"m1", "m3", "m4"}, baseline_armed=True))
                self.assertEqual(store.get_mail_session(account_id).ignored_ids,
                                 {"m1", "m3", "m4"})

                store.delete_account(account_id)
                self.assertIsNone(store.get_mail_session(account_id))
            finally:
                store.close()

    def test_migration_from_old_schema(self):
        with tempfile.TemporaryDirectory() as tmp:
            settings = Settings(home=Path(tmp))
            settings.paths.ensure()
            legacy = """
            CREATE TABLE accounts (
                id INTEGER PRIMARY KEY AUTOINCREMENT, service TEXT NOT NULL,
                email TEXT NOT NULL, password_enc BLOB,
                status TEXT NOT NULL DEFAULT 'created', profile_id TEXT,
                proxy TEXT, engine TEXT, created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL, verified_at TEXT, meta TEXT,
                artifact_dir TEXT, UNIQUE(service, email));
            """
            conn = sqlite3.connect(str(settings.paths.db))
            conn.executescript(legacy)
            conn.execute(
                "INSERT INTO accounts (service,email,status,created_at,updated_at)"
                " VALUES ('svc','old@example.com','pending','now','now')")
            conn.commit()
            conn.close()

            session = MailSessionTest()._session()
            for _ in range(2):
                store = Store(settings)
                try:
                    account = store.find_account("svc", "old@example.com")
                    self.assertIsNotNone(account)
                    self.assertEqual(account.status, "pending")
                    if _ == 0:
                        store.set_mail_session(account.id, session)
                    self.assertEqual(store.get_mail_session(account.id).mailbox.address,
                                     "a@voidash.bond")
                finally:
                    store.close()

    def test_corrupt_session_reports_error(self):
        with tempfile.TemporaryDirectory() as tmp:
            settings = Settings(home=Path(tmp))
            store = Store(settings)
            try:
                account_id = store.upsert_account(service="svc", email="x@example.com",
                                                  password="pw", status="pending")
                store.conn.execute("UPDATE accounts SET mail_session_enc=? WHERE id=?",
                                   (b"garbage", account_id))
                store.conn.commit()
                with self.assertRaises(mail_module.MailSessionError):
                    store.get_mail_session(account_id)
                self.assertEqual(store.get_account(account_id).status, "pending")
            finally:
                store.close()


class MailArmTest(unittest.TestCase):
    def _ctx(self, provider, messages, *, adapter_extra=None):
        from autoreg_pkg.flow import FlowContext
        data = {"name": "t", "steps": [{"goto": "https://example.test"}]}
        data.update(adapter_extra or {})
        adapter = load_adapter(self._write_adapter(data))
        return FlowContext(
            settings=Settings(home=Path(tempfile.mkdtemp(prefix="autoreg-arm-"))),
            adapter=adapter, store=None, run_id="arm", attempt=1,
            email="a@voidash.bond", password="pw",
            mailbox=mail_module.Mailbox(address="a@voidash.bond"),
            mail_provider=provider, profile={}, profile_dir=Path("."),
            proxy=None, artifacts_dir=Path("."),
        )

    def _write_adapter(self, data):
        import yaml
        tmp = Path(tempfile.mkdtemp(prefix="autoreg-adapter-"))
        path = tmp / "a.yaml"
        path.write_text(yaml.safe_dump(data), encoding="utf-8")
        return path

    def test_auto_arm_is_idempotent_and_force_refreshes(self):
        from autoreg_pkg.flow import _arm_if_needed
        provider = _StaticProvider([_msg("m1", "Your code is 111111")])
        ctx = self._ctx(provider, provider.items)
        _arm_if_needed(ctx)
        self.assertTrue(ctx.mail_armed)
        self.assertEqual(ctx.mail_ids, {"m1"})

        provider.items.append(_msg("m2", "Your code is 654321"))
        _arm_if_needed(ctx)
        self.assertEqual(ctx.mail_ids, {"m1"}, "auto re-arm must not swallow new mail")
        result = provider.wait_code(ctx.mailbox, timeout=1, interval=0.01,
                                    since_ids=set(ctx.mail_ids))
        self.assertEqual(result.code, "654321")

        provider.items.append(_msg("m3", "Your code is 765432"))
        _arm_if_needed(ctx, force=True)
        self.assertEqual(ctx.mail_ids, {"m1", "m2", "m3"})
        with self.assertRaises(MailTimeout):
            provider.wait_code(ctx.mailbox, timeout=0.2, interval=0.01,
                               since_ids=set(ctx.mail_ids))

    def test_inherited_baseline_is_never_rearmed(self):
        from autoreg_pkg.flow import _arm_if_needed
        provider = _StaticProvider([_msg("m1", "Your code is 111111")])
        ctx = self._ctx(provider, provider.items)
        ctx.mail_armed = False
        ctx.mail_auto_arm = False
        _arm_if_needed(ctx)
        self.assertEqual(ctx.mail_ids, set())
        self.assertFalse(ctx.mail_armed)
        # The explicit action still works, and only it.
        _arm_if_needed(ctx, force=True)
        self.assertEqual(ctx.mail_ids, {"m1"})


class AutomaticLogPrivacyTest(unittest.TestCase):
    def _context(self, directory, mode):
        from autoreg_pkg.flow import Adapter, FlowContext
        provider = _StaticProvider([_msg("privacy-mail", "Your code is 639517")])
        provider.items[0].subject = "Your verification code: 639517"
        return FlowContext(
            settings=Settings(home=directory),
            adapter=Adapter(path=directory / "privacy.yaml", data={
                "name": "privacy", "mode": mode, "steps": [{"log": "start"}],
                "mail": {"provider": "mock"}}),
            store=None, run_id="privacy", attempt=1, email="a@mock.test",
            password="fixture-password", mailbox=mail_module.Mailbox("a@mock.test"),
            mail_provider=provider, profile={}, profile_dir=directory,
            proxy=None, artifacts_dir=directory,
        )

    def test_otp_is_available_to_flow_but_absent_from_logs(self):
        import contextlib
        import io
        from autoreg_pkg.flow import _do_otp
        from autoreg_pkg.protocol import _otp
        with tempfile.TemporaryDirectory() as tmp:
            for mode, action in (("browser", _do_otp), ("protocol", _otp)):
                with self.subTest(mode=mode):
                    ctx = self._context(Path(tmp), mode)
                    output = io.StringIO()
                    with contextlib.redirect_stderr(output):
                        code = action(ctx, {"timeout": 1, "interval": 0.01})
                    self.assertEqual(code, "639517")
                    self.assertEqual(ctx.vars["otp"], code)
                    self.assertNotIn(code, output.getvalue())
                    self.assertNotIn(code, "\n".join(ctx.log_lines))

    def test_extracted_credentials_are_not_automatically_logged(self):
        import contextlib
        import io
        from autoreg_pkg.flow import _do_extract
        from autoreg_pkg.protocol import _extract
        secret = "fixture-private-credential-3e5c"
        with tempfile.TemporaryDirectory() as tmp:
            for mode, action in (("browser", _do_extract), ("protocol", _extract)):
                with self.subTest(mode=mode):
                    ctx = self._context(Path(tmp), mode)
                    ctx.vars["response"] = {"credential": secret}
                    output = io.StringIO()
                    with contextlib.redirect_stderr(output):
                        value = action(ctx, {"as": "credential", "from": "response",
                                             "path": "credential"})
                    self.assertEqual(value, secret)
                    self.assertEqual(ctx.vars["credential"], secret)
                    self.assertNotIn(secret, output.getvalue())
                    self.assertNotIn(secret, "\n".join(ctx.log_lines))


class VerifyStatusTest(unittest.TestCase):
    """A restore problem must never be reported as an invalid account."""

    def _adapter(self, body: str):
        import yaml
        tmp = Path(tempfile.mkdtemp(prefix="autoreg-verify-"))
        path = tmp / "a.yaml"
        path.write_text(body, encoding="utf-8")
        return load_adapter(path)

    def _settings(self):
        tmp = Path(tempfile.mkdtemp(prefix="autoreg-verify-home-"))
        settings = Settings(home=tmp)
        settings.paths.ensure()
        return settings

    def test_missing_session_keeps_original_status(self):
        from autoreg_pkg.runner import save_profile
        from autoreg_pkg.verify import verify_account
        from autoreg_pkg.identity import make_profile
        adapter = self._adapter(
            "name: v\nsteps:\n  - goto: https://example.test\n"
            "verify:\n  - otp:\n      timeout: 1\n")
        for status in ("pending", "created", "unverified"):
            with self.subTest(status=status):
                settings = self._settings()
                profile = make_profile(f"seed-{status}", os_name="windows")
                save_profile(settings, profile)
                store = Store(settings)
                try:
                    account_id = store.upsert_account(
                        service="v", email="a@example.com", password="pw",
                        status=status, profile_id=profile["id"])
                    account = store.get_account(account_id)
                    result = verify_account(settings, adapter, account, store=store)
                    self.assertFalse(result["ok"], result)
                    self.assertEqual(result["status"], status, result)
                    self.assertIn("MailSessionError", result["error"])
                    self.assertEqual(store.get_account(account_id).status, status)
                finally:
                    store.close()

    def test_mail_failure_classification(self):
        from autoreg_pkg.verify import _is_mail_failure
        self.assertTrue(_is_mail_failure("MailTimeout: no matching mail"))
        self.assertTrue(_is_mail_failure("MailError: HTTP 401 GET /messages"))
        self.assertTrue(_is_mail_failure("MailSessionError: Cannot restore stored mail session"))
        self.assertFalse(_is_mail_failure("FlowError: HTTP 429 too many requests"))
        self.assertFalse(_is_mail_failure(None))


class BrowserUpgradeTest(unittest.TestCase):
    def test_camoufox_cross_platform_candidates(self):
        from autoreg_pkg import browser
        root = Path("/tmp/camoufox-root")
        with mock.patch.object(browser.sys, "platform", "linux"):
            cands = [str(p).replace("\\", "/") for p in browser._camoufox_binary_candidates(root)]
            self.assertTrue(any(p.endswith("/camoufox") for p in cands))
            self.assertTrue(any(p.endswith("/camoufox-bin") for p in cands))
        with mock.patch.object(browser.sys, "platform", "darwin"):
            cands = [str(p).replace("\\", "/") for p in browser._camoufox_binary_candidates(root)]
            self.assertTrue(any(p.endswith("Camoufox.app/Contents/MacOS/camoufox") for p in cands))

    def test_cloakbrowser_and_invisible_check_do_not_download(self):
        from autoreg_pkg import browser
        fake_cloak = types.SimpleNamespace(binary_info=lambda: {"installed": False, "version": "146.0"})
        with mock.patch("importlib.util.find_spec", return_value=object()), \
                mock.patch.dict("sys.modules", {"cloakbrowser": fake_cloak}):
            ok, detail = browser.engine_available("cloakbrowser")
            self.assertFalse(ok)
            self.assertIn("not fetched", detail)

        fake_cloak_ok = types.SimpleNamespace(binary_info=lambda: {"installed": True, "version": "146.0"})
        with mock.patch("importlib.util.find_spec", return_value=object()), \
                mock.patch.dict("sys.modules", {"cloakbrowser": fake_cloak_ok}):
            ok, detail = browser.engine_available("cloakbrowser")
            self.assertTrue(ok)
            self.assertEqual(detail, "cloakbrowser 146.0")

        with tempfile.TemporaryDirectory() as tmp:
            vdir = Path(tmp) / "firefox-52"
            vdir.mkdir(parents=True)
            fake_seal = types.SimpleNamespace(
                tag="firefox-52",
                asset_for=lambda plat, arch: types.SimpleNamespace(entry_rel="firefox"),
            )
            fake_dl = types.SimpleNamespace(
                active_seal=lambda: fake_seal,
                cache_dir_for_seal=lambda seal: vdir,
            )
            fake_inv_core = types.SimpleNamespace(download=fake_dl)
            fake_inv_pw = types.SimpleNamespace(
                ensure_binary=mock.Mock(side_effect=AssertionError("must not download")),
            )
            with mock.patch("importlib.util.find_spec", return_value=object()), \
                    mock.patch.dict("sys.modules", {
                        "invisible_playwright": fake_inv_pw,
                        "invisible_core": fake_inv_core,
                        "invisible_core.download": fake_dl,
                    }):
                ok, detail = browser.engine_available("invisible")
                self.assertFalse(ok)
                self.assertIn("not fetched", detail)
                (vdir / "firefox").write_text("bin", encoding="utf-8")
                ok2, detail2 = browser.engine_available("invisible")
                self.assertTrue(ok2)
                self.assertEqual(detail2, "invisible_playwright firefox-52")
                fake_inv_pw.ensure_binary.assert_not_called()

    def test_resolve_engine_priority(self):
        from autoreg_pkg import browser
        avail = {"camoufox": False, "cloakbrowser": True, "invisible": True,
                 "patchright": True, "playwright": True}
        with mock.patch.object(browser, "engine_available", side_effect=lambda e: (avail[e], e)):
            self.assertEqual(browser.resolve_engine("auto", stealth=True), "cloakbrowser")
            self.assertEqual(browser.resolve_engine("auto", stealth=False), "patchright")


class CaptchaUpgradeTest(unittest.TestCase):
    def test_spec_from_preserves_type_and_v3_fields(self):
        from autoreg_pkg.captcha import spec_from
        with tempfile.TemporaryDirectory() as tmp:
            settings = Settings(home=Path(tmp))
            for kind in ("hcaptcha", "recaptcha", "recaptcha_v3"):
                spec = spec_from(settings, {
                    "provider": "2captcha", "type": kind, "sitekey": "k",
                    "min_score": 0.7, "enterprise": True,
                })
                self.assertEqual(spec.type, kind)
                self.assertEqual(spec.min_score, 0.7)
                self.assertTrue(spec.enterprise)

    def test_twocaptcha_proxy_url_encoding(self):
        from autoreg_pkg.captcha import _proxy_fields
        from autoreg_pkg.proxy import parse_proxy
        p = parse_proxy("socks5://u:p%40w@1.2.3.4:1080")
        fields = _proxy_fields(p, two_captcha=True)
        self.assertEqual(fields["proxytype"], "SOCKS5")
        self.assertEqual(fields["proxy"], "u:p%40w@1.2.3.4:1080")

    def test_createtask_solvers_and_capsolver(self):
        from autoreg_pkg.captcha import CapMonster, CapSolver, CaptchaSpec, YesCaptcha
        from autoreg_pkg.proxy import parse_proxy
        proxy = parse_proxy("http://u:p@1.2.3.4:8080")
        cs = CapSolver(CaptchaSpec(type="turnstile", sitekey="s", provider="capsolver",
                                   page_url="https://x.test", action="reg", cdata="cd",
                                   proxy=proxy, extra={"key": "k"}))
        task = cs._build_task(CaptchaSpec(type="turnstile", sitekey="s", provider="capsolver",
                                          page_url="https://x.test", action="reg", cdata="cd",
                                          proxy=proxy, extra={"key": "k"}))
        self.assertEqual(task["type"], "AntiTurnstileTaskProxyLess")
        self.assertEqual(task["metadata"], {"action": "reg", "cdata": "cd"})
        self.assertNotIn("proxyAddress", task)

        cm = CapMonster(CaptchaSpec(type="recaptcha_v3", sitekey="s", provider="capmonster",
                                    page_url="https://x.test", action="submit", min_score=0.7,
                                    enterprise=True, extra={"key": "k"}))
        t2 = cm._build_task(CaptchaSpec(type="recaptcha_v3", sitekey="s", provider="capmonster",
                                        page_url="https://x.test", action="submit", min_score=0.7,
                                        enterprise=True, extra={"key": "k"}))
        self.assertEqual(t2["type"], "RecaptchaV3TaskProxyless")
        self.assertEqual(t2["pageAction"], "submit")
        self.assertEqual(t2["minScore"], 0.7)
        self.assertTrue(t2["isEnterprise"])
        self.assertEqual(cm._extract_token({"solution": {"gRecaptchaResponse": "tok-123"}}), "tok-123")

        yc = YesCaptcha(CaptchaSpec(type="hcaptcha", sitekey="s", provider="yescaptcha",
                                    page_url="https://x.test", proxy=proxy, extra={"key": "k"}))
        t3 = yc._build_task(CaptchaSpec(type="hcaptcha", sitekey="s", provider="yescaptcha",
                                        page_url="https://x.test", proxy=proxy, extra={"key": "k"}))
        self.assertEqual(t3["type"], "HCaptchaTask")
        self.assertEqual(t3["proxyAddress"], "1.2.3.4")


class MailAndProxyUpgradeTest(unittest.TestCase):
    def test_http_json_retries_429_with_retry_after(self):
        from autoreg_pkg import mail
        r429 = mock.Mock(status_code=429, headers={"Retry-After": "0.1"}, text="rate limited")
        r200 = mock.Mock(status_code=200, headers={}, content=b'{"ok":true}')
        r200.json.return_value = {"ok": True}
        with mock.patch("requests.request", side_effect=[r429, r200]) as req_mock, \
                mock.patch("time.sleep") as sleep_mock:
            out = mail._http_json("GET", "https://api.example.test/messages")
        self.assertEqual(out, {"ok": True})
        self.assertEqual(req_mock.call_count, 2)
        sleep_mock.assert_called_once()

    def test_russian_otp_label(self):
        from autoreg_pkg.mail import extract_code
        code, how = extract_code("Ваш код подтверждения: 482910")
        self.assertEqual(code, "482910")
        self.assertEqual(how, "keyword")

    def test_tigrmail_provider(self):
        from autoreg_pkg.mail import TigrMailProvider
        p = TigrMailProvider({"key": "tgr-key"})
        with mock.patch("autoreg_pkg.mail._http_json", side_effect=[
            {"id": "box-1", "address": "qa@tigr.test"},
            {"messages": [{"id": "m1", "from": "a@b.test", "subject": "OTP", "body": "Code: 731904"}]},
        ]):
            box = p.create()
            self.assertEqual(box.address, "qa@tigr.test")
            msgs = p.messages(box)
            self.assertEqual(len(msgs), 1)
            self.assertIn("731904", msgs[0].body)

    def test_mailtm_filters_inactive_domains(self):
        from autoreg_pkg.mail import MailTMProvider
        p = MailTMProvider({})
        with mock.patch("autoreg_pkg.mail._http_json", side_effect=[
            {"hydra:member": [
                {"domain": "dead.test", "isActive": False},
                {"domain": "live.test", "isActive": True},
            ]},
            {"id": "1"},
            {"token": "tok"},
        ]):
            box = p.create()
        self.assertTrue(box.address.endswith("@live.test"))

    def test_proxy_probe_falls_back_to_ipwho(self):
        from autoreg_pkg.proxy import parse_proxy, probe
        ipwho_resp = mock.Mock(status_code=200)
        ipwho_resp.raise_for_status = mock.Mock()
        ipwho_resp.json.return_value = {
            "success": True, "ip": "1.2.3.4", "country": "Germany",
            "country_code": "DE", "region": "Berlin", "city": "Berlin",
            "timezone": {"id": "Europe/Berlin"},
            "connection": {"isp": "ISP", "org": "ORG", "asn": 12345},
        }
        # HTTPS-first: ipwho.is is tried first (no plaintext ip-api.com leak).
        with mock.patch("requests.get", return_value=ipwho_resp) as get_mock:
            geo = probe(None)
        self.assertTrue(get_mock.call_args[0][0].startswith("https://ipwho.is"))
        self.assertEqual(geo["country_code"], "DE")
        self.assertEqual(geo["timezone"], "Europe/Berlin")
        self.assertEqual(geo["as"], "AS12345")

        # socks5:// uses socks5h:// for remote DNS in HTTP clients.
        px = parse_proxy("socks5://u:p@1.2.3.4:1080")
        self.assertTrue(px.requests()["https"].startswith("socks5h://"))

        # Falls back to ip-api only when HTTPS probes fail.
        ipapi_resp = mock.Mock(status_code=200)
        ipapi_resp.raise_for_status = mock.Mock()
        ipapi_resp.json.return_value = {
            "status": "success", "query": "5.6.7.8", "country": "Poland",
            "countryCode": "PL", "regionName": "MZ", "city": "Warsaw",
            "timezone": "Europe/Warsaw", "isp": "ISP", "org": "ORG", "as": "AS99",
        }
        with mock.patch("requests.get", side_effect=[requests.Timeout("t"), ipapi_resp]), \
                mock.patch.dict("os.environ", {"IPINFO_TOKEN": ""}):
            geo2 = probe(None)
        self.assertEqual(geo2["country_code"], "PL")

    def test_redact_url_credentials(self):
        from autoreg_pkg.util import redact
        s = redact("Proxy failed http://alice:supersecret@10.0.0.1:8080/test")
        self.assertNotIn("supersecret", s)
        self.assertIn("http://alice:***@10.0.0.1:8080", s)


class SmsAndFlowFixTest(unittest.TestCase):
    def test_sms_providers_parse_responses(self):
        from autoreg_pkg.sms import FiveSimProvider, HeroSmsProvider, SmsPoolProvider
        hero = HeroSmsProvider({"key": "k"})
        with mock.patch("autoreg_pkg.sms._sms_request", side_effect=[
            "ACCESS_NUMBER:42:15551234567",
            "STATUS_OK:654321",
            "OK",
        ]):
            order = hero.buy()
            self.assertEqual(order.id, "42")
            self.assertEqual(order.phone, "+15551234567")
            res = hero.wait_code(order, timeout=2, interval=0.01)
            self.assertEqual(res.code, "654321")
            hero.cancel(order)

        fivesim = FiveSimProvider({"key": "tok", "service": "tg"})
        with mock.patch("autoreg_pkg.sms._sms_request", side_effect=[
            {"id": 77, "phone": "+48123456789"},
            {"status": "RECEIVED", "sms": [{"code": "909101", "text": "Code 909101"}]},
        ]):
            order = fivesim.buy()
            res = fivesim.wait_code(order, timeout=2, interval=0.01)
            self.assertEqual(res.code, "909101")

        pool = SmsPoolProvider({"key": "k", "service": "openai"})
        with mock.patch("autoreg_pkg.sms._sms_request", side_effect=[
            {"success": 1, "order_id": "ord-9", "phonenumber": "15550001111"},
            {"status": 3, "sms": "778899", "full_sms": "Your code is 778899"},
        ]):
            order = pool.buy()
            res = pool.wait_code(order, timeout=2, interval=0.01)
            self.assertEqual(res.code, "778899")

    def test_protocol_step_retry_as_captcha_and_sms_cancel_on_failure(self):
        import contextlib
        import io
        from autoreg_pkg.identity import make_profile
        from autoreg_pkg.protocol import run_protocol_flow
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            adapter_path = root / "proto.yaml"
            adapter_path.write_text(
                "name: proto-upgrade\n"
                "mode: protocol\n"
                "sms:\n"
                "  provider: custom_http\n"
                "  base: https://sms.example.test\n"
                "  buy:\n"
                "    method: POST\n"
                "    path: /buy\n"
                "  status:\n"
                "    method: GET\n"
                "    path: /status\n"
                "  cancel:\n"
                "    method: POST\n"
                "    path: /cancel\n"
                "steps:\n"
                "  - action: extract\n"
                "    from: seed_obj\n"
                "    path: token\n"
                "    as: extracted_tok\n"
                "  - captcha:\n"
                "      provider: static\n"
                "      token: static-tok\n"
                "  - sms_buy: {}\n"
                "  - action: assert\n"
                "    var: phone\n"
                "    equals: '+19990001111'\n"
                "  - action: assert\n"
                "    var: missing_should_fail\n"
                "    equals: 'yes'\n"
                "    retry: {times: 1, delay: 0.01}\n",
                encoding="utf-8",
            )
            adapter = load_adapter(adapter_path)
            settings = Settings(home=root)
            settings.paths.ensure()
            profile = make_profile("proto-seed", os_name="windows")
            ctx = FlowContext(
                settings=settings, adapter=adapter, store=None, run_id="r1", attempt=1,
                email="a@example.com", password="pw", mailbox=None, mail_provider=None,
                profile=profile, profile_dir=root / "p", proxy=None, artifacts_dir=root / "art",
                vars={"seed_obj": {"token": "abc-123"}},
            )
            calls = []

            def fake_sms_req(method, url, **kwargs):
                calls.append((method, url))
                if url.endswith("/buy"):
                    return {"id": "ord-1", "phone": "+19990001111"}
                if url.endswith("/cancel"):
                    return {"ok": True}
                return {}

            with mock.patch("autoreg_pkg.sms._sms_request", side_effect=fake_sms_req):
                with self.assertRaises(FlowError):
                    run_protocol_flow(ctx)
            self.assertEqual(ctx.vars["extracted_tok"], "abc-123")
            self.assertEqual(ctx.vars["captcha_token"], "static-tok")
            self.assertTrue(any(u.endswith("/cancel") for _, u in calls))

    def test_sms_code_privacy_from_logs(self):
        import contextlib
        import io
        from autoreg_pkg.flow import _do_sms_code
        from autoreg_pkg.sms import SmsOrder, SmsProvider, SmsResult
        secret_code = "847291"
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            adapter_path = root / "a.yaml"
            adapter_path.write_text("name: a\nsteps:\n  - log: hi\n", encoding="utf-8")
            settings = Settings(home=root)
            ctx = FlowContext(
                settings=settings, adapter=load_adapter(adapter_path), store=None,
                run_id="r1", attempt=1, email="a@example.com", password="pw",
                mailbox=None, mail_provider=None, profile={}, profile_dir=root,
                proxy=None, artifacts_dir=root,
            )
            fake_provider = mock.Mock(spec=SmsProvider)
            fake_provider.wait_code.return_value = SmsResult(
                code=secret_code, text=f"Code is {secret_code}",
                order=SmsOrder(id="1", phone="+1555", provider="mock"),
            )
            ctx.sms_provider = fake_provider
            ctx.sms_order = SmsOrder(id="1", phone="+1555", provider="mock")
            out = io.StringIO()
            with contextlib.redirect_stderr(out):
                got = _do_sms_code(ctx, {"timeout": 1})
            self.assertEqual(got, secret_code)
            self.assertEqual(ctx.vars["sms_code"], secret_code)
            self.assertNotIn(secret_code, out.getvalue())
            self.assertNotIn(secret_code, "\n".join(ctx.log_lines))


class Top1UpgradesTest(unittest.TestCase):
    def test_pool_file_and_check_pool(self):
        from autoreg_pkg.proxy import check_pool, pool_from_settings
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            home = root / ".autoreg"
            home.mkdir(parents=True)
            (home / "proxies.txt").write_text(
                "# comment\nhttp://u:p@1.1.1.1:8080\nsocks5://2.2.2.2:1080\n",
                encoding="utf-8",
            )
            (home / "config.yaml").write_text(
                "proxy:\n  pool_file: proxies.txt\n", encoding="utf-8",
            )
            from autoreg_pkg.config import load_settings
            settings = load_settings(home)
            pool = pool_from_settings(settings)
            self.assertEqual(len(pool), 2)

            def fake_probe(proxy, timeout=12.0):
                if proxy.host == "2.2.2.2":
                    raise ProxyError("dead")
                return {"ip": "1.1.1.1", "country_code": "US", "timezone": "America/New_York"}

            with mock.patch("autoreg_pkg.proxy.probe", side_effect=fake_probe):
                res = check_pool(pool)
            self.assertEqual([r["ok"] for r in res], [True, False])
            self.assertTrue(pool.health()["http://1.1.1.1:8080 (auth)"]["ok"])
            self.assertFalse(pool.health()["socks5://2.2.2.2:1080"]["ok"])

    def test_runner_circuit_breaker_and_proxy_rotation(self):
        from autoreg_pkg.runner import run_batch
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            home = root / ".autoreg"
            home.mkdir(parents=True)
            (home / "config.yaml").write_text(
                "limits:\n  min_delay: 0\n  delay_jitter: 0\n  attempts: 2\n"
                "identity:\n  align_geo: false\n"
                "proxy:\n  health_check: false\n  pool:\n"
                "    - http://1.1.1.1:8001\n    - http://2.2.2.2:8002\n",
                encoding="utf-8",
            )
            adapter = root / "a.yaml"
            adapter.write_text("name: brk\nmode: protocol\nsteps:\n  - log: hi\n", encoding="utf-8")
            from autoreg_pkg.config import load_settings
            settings = load_settings(home)
            seen_proxies = []

            def fake_run_flow(ctx):
                seen_proxies.append(ctx.proxy.safe() if ctx.proxy else None)
                raise ProxyError("proxy dead")

            with mock.patch("autoreg_pkg.runner.run_flow", side_effect=fake_run_flow), \
                    mock.patch("autoreg_pkg.runner.time.sleep"):
                summary = run_batch(settings, adapter, count=5, concurrency=1,
                                    max_consecutive_failures=2)
            self.assertEqual(summary.failed, 2)
            self.assertTrue(any("circuit breaker" in e for e in summary.errors))
            # Attempt 1 and Attempt 2 rotated to a second proxy on ProxyError
            self.assertEqual(len(set(seen_proxies[:2])), 2)

    def test_when_unless_and_wait_any(self):
        from autoreg_pkg.flow import _do_wait_any, _should_skip_step, normalize_step
        from autoreg_pkg.identity import make_profile
        from autoreg_pkg.protocol import run_protocol_flow
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            ap = root / "cond.yaml"
            ap.write_text(
                "name: cond\nmode: protocol\nsteps:\n"
                "  - action: set\n    flag: yes\n"
                "  - action: set\n    ran_when: true\n    when: {var: flag, equals: yes}\n"
                "  - action: set\n    skipped_when: true\n    when: {var: flag, equals: no}\n"
                "  - action: set\n    skipped_unless: true\n    unless: {var: flag, exists: true}\n",
                encoding="utf-8",
            )
            settings = Settings(home=root)
            settings.paths.ensure()
            ctx = FlowContext(
                settings=settings, adapter=load_adapter(ap), store=None, run_id="r1", attempt=1,
                email="a@x.test", password="pw", mailbox=None, mail_provider=None,
                profile=make_profile("cond", os_name="windows"), profile_dir=root,
                proxy=None, artifacts_dir=root,
            )
            run_protocol_flow(ctx)
            self.assertTrue(ctx.vars.get("ran_when"))
            self.assertNotIn("skipped_when", ctx.vars)
            self.assertNotIn("skipped_unless", ctx.vars)

            # wait_any: ok match, fast error match, timeout
            class FakeLoc:
                def __init__(self, visible, text=""):
                    self._visible = visible
                    self._text = text
                    self.first = self

                def count(self):
                    return 1 if self._visible else 0

                def is_visible(self):
                    return self._visible

                def inner_text(self):
                    return self._text

            class FakePage:
                def __init__(self, mapping):
                    self.mapping = mapping
                    self.url = "https://x.test"

                def locator(self, sel):
                    return self.mapping.get(sel, FakeLoc(False))

            ctx.page = FakePage({"#ok": FakeLoc(True)})
            self.assertEqual(_do_wait_any(ctx, {"ok": "#ok", "error": "#err", "timeout": 1}), "#ok")
            self.assertEqual(ctx.vars["wait_any_matched"], "#ok")

            ctx.page = FakePage({"#err": FakeLoc(True, "Email already exists")})
            with self.assertRaises(FlowError) as cm:
                _do_wait_any(ctx, {"ok": "#ok", "error": "#err", "timeout": 1})
            self.assertIn("Email already exists", str(cm.exception))

            ctx.page = FakePage({})
            with self.assertRaises(FlowError):
                _do_wait_any(ctx, {"ok": "#ok", "error": "#err", "timeout": 0.1, "poll": 0.02})

    def test_captcha_balance_and_check_balance(self):
        from autoreg_pkg.captcha import CapSolver, CaptchaSpec, TwoCaptcha, check_balance
        r2c = mock.Mock(status_code=200)
        r2c.json.return_value = {"status": 1, "request": "12.34"}
        with mock.patch("requests.get", return_value=r2c):
            bal = TwoCaptcha(CaptchaSpec(provider="2captcha", extra={"key": "k"})).balance()
        self.assertEqual(bal, 12.34)

        rcs = mock.Mock(status_code=200)
        rcs.json.return_value = {"errorId": 0, "balance": 55.5}
        with mock.patch("requests.post", return_value=rcs):
            bal2 = CapSolver(CaptchaSpec(provider="capsolver", extra={"key": "k"})).balance()
        self.assertEqual(bal2, 55.5)

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "config.yaml").write_text(
                "captcha:\n  default: capsolver\n  providers:\n    capsolver: {key: k}\n",
                encoding="utf-8",
            )
            from autoreg_pkg.config import load_settings
            with mock.patch("requests.post", return_value=rcs):
                self.assertEqual(check_balance(load_settings(root)), 55.5)

    def test_recon_auth_stack_and_detected_sitekey(self):
        from autoreg_pkg.recon import _build_skeleton, _detect_auth_stacks
        stacks = _detect_auth_stacks(
            [{"url": "https://proj.supabase.co/auth/v1/signup"}],
            {"scripts": ["https://cdn.example/app.js"], "iframes": [], "html": ""},
        )
        self.assertIn("supabase_gotrue", stacks)
        skel = _build_skeleton("https://x.test/signup", "https://x.test/signup", {
            "protections": ["cloudflare_turnstile"],
            "captcha": {"type": "turnstile", "sitekey": "0x4REALKEY", "callback": "onCf", "action": "reg"},
            "controls": [],
        })
        self.assertEqual(skel["captcha"]["sitekey"], "0x4REALKEY")
        self.assertEqual(skel["captcha"]["callback"], "onCf")
        self.assertEqual(skel["captcha"]["action"], "reg")

    def test_store_runs_stats_and_filtered_export(self):
        with tempfile.TemporaryDirectory() as tmp:
            settings = Settings(home=Path(tmp))
            store = Store(settings)
            try:
                store.upsert_account(
                    service="svc", email="v@x.test", password="pw1", status="verified",
                    proxy="http://1.1.1.1:80 (auth)", proxy_secret="http://u:p@1.1.1.1:80",
                )
                store.upsert_account(service="svc", email="p@x.test", password="pw2", status="pending")
                store.record_run(run_id="r1", service="svc", email="v@x.test",
                                 status="success", started_at="2026-12-11T00:00:00Z")
                store.record_run(run_id="r2", service="svc", email="f@x.test",
                                 status="failed", started_at="2026-12-11T00:01:00Z",
                                 error="timeout", meta={"kind": "proxy"})
                runs = store.list_runs(service="svc", status="failed")
                self.assertEqual(len(runs), 1)
                self.assertEqual(runs[0]["meta"]["kind"], "proxy")
                st = store.stats(service="svc")
                self.assertEqual(st["accounts"]["by_status"]["verified"], 1)
                self.assertEqual(st["runs"]["errors_by_kind"]["proxy"], 1)
                self.assertEqual(st["runs"]["success_rate"], 0.5)
                out_path = Path(tmp) / "verified.json"
                store.export(out_path, include_secrets=True, service="svc", status="verified")
                exported = json.loads(out_path.read_text(encoding="utf-8"))
                self.assertEqual(len(exported), 1)
                self.assertEqual(exported[0]["email"], "v@x.test")
                self.assertEqual(exported[0]["proxy_secret"], "http://u:p@1.1.1.1:80")
            finally:
                store.close()

    def test_mcp_server_initialize_list_and_calls(self):
        import autoreg_mcp
        init_res = autoreg_mcp.handle_request({"jsonrpc": "2.0", "id": 1, "method": "initialize"})
        self.assertEqual(init_res["result"]["serverInfo"]["name"], "autoreg")
        tools_res = autoreg_mcp.handle_request({"jsonrpc": "2.0", "id": 2, "method": "tools/list"})
        names = {t["name"] for t in tools_res["result"]["tools"]}
        self.assertIn("autoreg_doctor", names)
        self.assertIn("autoreg_run", names)
        with tempfile.TemporaryDirectory() as tmp:
            settings = Settings(home=Path(tmp))
            store = Store(settings)
            store.upsert_account(service="mcp", email="a@mcp.test", password="super-secret-pw", status="verified")
            store.close()
            doc_res = autoreg_mcp.handle_request({
                "jsonrpc": "2.0", "id": 3, "method": "tools/call",
                "params": {"name": "autoreg_doctor", "arguments": {"home": tmp}},
            })
            self.assertFalse(doc_res["result"]["isError"])
            val_res = autoreg_mcp.handle_request({
                "jsonrpc": "2.0", "id": 4, "method": "tools/call",
                "params": {"name": "autoreg_adapters_validate", "arguments": {"all": True, "home": tmp}},
            })
            self.assertFalse(val_res["result"]["isError"])
            acc_res = autoreg_mcp.handle_request({
                "jsonrpc": "2.0", "id": 5, "method": "tools/call",
                "params": {"name": "autoreg_accounts", "arguments": {"action": "list", "home": tmp}},
            })
            text = acc_res["result"]["content"][0]["text"]
            self.assertIn("a@mcp.test", text)
            self.assertNotIn("super-secret-pw", text)
            stats_res = autoreg_mcp.handle_request({
                "jsonrpc": "2.0", "id": 6, "method": "tools/call",
                "params": {"name": "autoreg_accounts", "arguments": {"action": "stats", "home": tmp}},
            })
            self.assertIn("verified", stats_res["result"]["content"][0]["text"])

    def test_protocol_mode_runs_without_browser_engine(self):
        from autoreg_pkg.browser import BrowserError
        from autoreg_pkg.runner import run_batch
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            ap = root / "p.yaml"
            ap.write_text("name: proto\nmode: protocol\nsteps:\n  - log: ok\n", encoding="utf-8")
            settings = Settings(home=root)
            settings.paths.ensure()
            with mock.patch("autoreg_pkg.runner.resolve_engine", side_effect=BrowserError("none")):
                summary = run_batch(settings, ap, count=1, dry_run=True)
            self.assertEqual(summary.results[0]["engine"], "auto")
            self.assertEqual(summary.results[0]["mode"], "protocol")


class V120UpgradeTest(unittest.TestCase):
    def test_camoucat_preferred_and_binary_candidates(self):
        from autoreg_pkg import browser
        with mock.patch.object(browser.importlib.util, "find_spec",
                               side_effect=lambda name: object() if name == "camoucat" else None):
            self.assertEqual(browser._find_camou_package(), "camoucat")
        root = Path("/tmp/camoucat-root")
        with mock.patch.object(browser.sys, "platform", "linux"):
            cands = [str(p).replace("\\", "/") for p in browser._camoufox_binary_candidates(root)]
            self.assertTrue(any(p.endswith("/camoucat") for p in cands))
            self.assertTrue(any(p.endswith("/camoufox") for p in cands))

    def test_cloakbrowser_no_viewport_and_geoip(self):
        from autoreg_pkg import browser
        from autoreg_pkg.identity import make_profile
        from autoreg_pkg.proxy import parse_proxy
        captured = {}
        fake_cloak = types.SimpleNamespace(
            launch_persistent_context=lambda **kw: captured.update(kw) or mock.Mock(),
        )
        profile = make_profile("cloak-v120", os_name="windows", engine="cloakbrowser")
        px = parse_proxy("http://u:p@1.2.3.4:8080")
        with tempfile.TemporaryDirectory() as tmp, \
                mock.patch.object(browser, "resolve_engine", return_value="cloakbrowser"), \
                mock.patch.dict("sys.modules", {"cloakbrowser": fake_cloak}):
            sess = browser.BrowserSession(profile=profile, profile_dir=Path(tmp), proxy=px, engine="cloakbrowser")
            sess._start_cloakbrowser()
        self.assertNotIn("viewport", captured)
        self.assertTrue(captured.get("geoip"))
        self.assertTrue(any(a.startswith("--window-size=") for a in captured.get("args", [])))

    def test_invisible_omits_timezone_when_proxied_without_geo(self):
        from autoreg_pkg import browser
        from autoreg_pkg.identity import make_profile
        from autoreg_pkg.proxy import parse_proxy
        captured = {}

        class FakeInv:
            def __init__(self, **kw):
                captured.update(kw)

            def __enter__(self):
                return mock.Mock()

        profile = make_profile("inv-v120", os_name="windows", engine="invisible")
        px = parse_proxy("http://1.2.3.4:8080")
        with tempfile.TemporaryDirectory() as tmp, \
                mock.patch.object(browser, "resolve_engine", return_value="invisible"), \
                mock.patch.dict("sys.modules", {"invisible_playwright": types.SimpleNamespace(InvisiblePlaywright=FakeInv)}):
            sess = browser.BrowserSession(profile=profile, profile_dir=Path(tmp), proxy=px, engine="invisible")
            sess._start_invisible()
        self.assertNotIn("timezone", captured)

    def test_cdp_engine_available(self):
        from autoreg_pkg import browser
        with mock.patch.dict("os.environ", {"AUTOREG_CDP_URL": ""}), \
                mock.patch.object(browser.importlib.util, "find_spec", return_value=object()):
            ok, _ = browser.engine_available("cdp")
            self.assertFalse(ok)
        with mock.patch.dict("os.environ", {"AUTOREG_CDP_URL": "ws://127.0.0.1:9222"}), \
                mock.patch.object(browser.importlib.util, "find_spec", return_value=object()):
            ok, detail = browser.engine_available("cdp")
            self.assertTrue(ok)
            self.assertIn("9222", detail)

    def test_sms_compat_providers_and_max_price(self):
        from autoreg_pkg.sms import SMS_PROVIDERS, SmsManProvider
        for name in ("herosms", "sms_man", "tiger_sms", "grizzlysms", "vak_sms"):
            self.assertIn(name, SMS_PROVIDERS)
        captured = {}

        def fake_req(method, url, params=None, **kw):
            captured["url"] = url
            captured["params"] = params
            return "ACCESS_NUMBER:99:15551230000"

        p = SmsManProvider({"key": "k", "max_price": 0.5})
        with mock.patch("autoreg_pkg.sms._sms_request", side_effect=fake_req):
            order = p.buy()
        self.assertEqual(order.id, "99")
        self.assertIn("api.sms-man.com", captured["url"])
        self.assertEqual(captured["params"]["maxPrice"], 0.5)

    def test_multilingual_otp_url_unwrap_and_mailpit(self):
        from autoreg_pkg.mail import MailpitProvider, extract_code, extract_link
        self.assertEqual(extract_code("您的验证码是482910")[0], "482910")
        self.assertEqual(extract_code("رمز التحقق: ٤٨٢٩١٠")[0], "482910")
        wrapped = "https://eur01.safelinks.protection.outlook.com/?url=https%3A%2F%2Fapp.test%2Fverify%3Ft%3Dabc&data=1"
        self.assertEqual(extract_link(wrapped, r"https://[^\s]+"), "https://app.test/verify?t=abc")
        mp = MailpitProvider({"domain": "qa.local"})
        box = mp.create()
        self.assertTrue(box.address.endswith("@qa.local"))
        with mock.patch("autoreg_pkg.mail._http_json", side_effect=[
            {"messages": [{"ID": "m1", "Subject": "Verify"}]},
            {"ID": "m1", "From": {"Address": "noreply@qa.local"}, "Subject": "Verify", "Text": "Code: 918273"},
        ]):
            msgs = mp.messages(box)
        self.assertEqual(len(msgs), 1)
        self.assertIn("918273", msgs[0].body)

    def test_generic_createtask_and_recon_2026_signatures(self):
        from autoreg_pkg.captcha import CaptchaSpec, GenericCreateTask
        from autoreg_pkg.recon import _detect_auth_stacks, _detect_protection
        with self.assertRaises(ConfigError):
            GenericCreateTask(CaptchaSpec(provider="createtask", extra={"key": "k"}))
        solver = GenericCreateTask(CaptchaSpec(provider="createtask", base="https://s.test", extra={"key": "k"}))
        self.assertEqual(solver.base, "https://s.test")
        prots = _detect_protection([{"url": "https://challenges.cloudflare-cn.com/x"}], {"scripts": ["gt4.js", "altcha.min.js"], "iframes": [], "html": ""})
        self.assertIn("cloudflare_turnstile_cn", prots)
        self.assertIn("geetest_v4", prots)
        self.assertIn("altcha", prots)
        stacks = _detect_auth_stacks([{"url": "https://app.test/api/auth/sign-up"}], {"scripts": ["better-auth", "workos.com"], "iframes": [], "html": ""})
        self.assertIn("better_auth", stacks)
        self.assertIn("workos", stacks)

    def test_mcp_2026_negotiation_and_structured_content(self):
        import autoreg_mcp
        init_res = autoreg_mcp.handle_request({
            "jsonrpc": "2.0", "id": 1, "method": "initialize",
            "params": {"protocolVersion": "2026-07-28"},
        })
        self.assertEqual(init_res["result"]["protocolVersion"], "2026-07-28")
        self.assertEqual(init_res["result"]["serverInfo"]["version"], "2.0.0")
        with tempfile.TemporaryDirectory() as tmp:
            res = autoreg_mcp.handle_request({
                "jsonrpc": "2.0", "id": 2, "method": "tools/call",
                "params": {"name": "autoreg_doctor", "arguments": {"home": tmp}},
            })
            self.assertFalse(res["result"]["isError"])
            self.assertIn("structuredContent", res["result"])
            self.assertEqual(res["result"]["structuredContent"]["version"], "2.0.0")


class V200UpgradeTest(unittest.TestCase):
    def test_selfheal_aria_parse_rank_and_cache(self):
        from autoreg_pkg.flow import FlowContext, _run_browser_step_with_heal, load_adapter
        from autoreg_pkg.selfheal import SelectorCache, extract_hints, parse_aria_snapshot, rank_candidates

        snap = """
- document:
  - textbox "Work email address" [ref=e1]
  - button "Continue with email" [ref=e2]
"""
        cands = parse_aria_snapshot(snap)
        ranked = rank_candidates(cands, action="fill", hints=extract_hints("#old-email", {"heal_hint": "email"}))
        self.assertEqual(ranked[0][1].name, "Work email address")

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            ap = root / "a.yaml"
            ap.write_text("name: sh-svc\nsteps:\n  - click: '#old-btn'\n", encoding="utf-8")
            settings = Settings(home=root)
            calls = []

            class FakeSession:
                def aria_snapshot(self, max_chars=8000):
                    return snap

            def fake_exec(ctx, action, params):
                calls.append(params.get("target"))
                if params.get("target") == "#old-btn":
                    raise RuntimeError("selector timeout")
                return "clicked"

            ctx = FlowContext(
                settings=settings, adapter=load_adapter(ap), store=None,
                run_id="r1", attempt=1, email="a@x.test", password="pw",
                mailbox=None, mail_provider=None, profile={}, profile_dir=root,
                proxy=None, artifacts_dir=root, session=FakeSession(), page=mock.Mock(),
            )
            with mock.patch("autoreg_pkg.flow.execute_browser_step", side_effect=fake_exec):
                res = _run_browser_step_with_heal(ctx, 1, "click", {"target": "#old-btn", "heal_hint": "continue"})
            self.assertEqual(res, "clicked")
            self.assertEqual(ctx.self_heals, 1)
            cache = SelectorCache(root / "selector_cache.json")
            ck = cache.key("sh-svc", 1, "click", "#old-btn")
            self.assertEqual(cache.get(ck), {"role": "button", "name": "Continue with email"})

    def test_totp_rfc6238_stdlib_and_privacy(self):
        import contextlib
        import io
        from autoreg_pkg.flow import FlowContext, _do_totp, load_adapter
        from autoreg_pkg.totp import _stdlib_totp, generate_totp, parse_otpauth, verify_totp

        secret = "GEZDGNBVGY3TQOJQGEZDGNBVGY3TQOJQ"
        self.assertEqual(_stdlib_totp(secret, digits=8, timestamp=59), "94287082")
        self.assertEqual(generate_totp(secret, digits=8, timestamp=1111111109), "07081804")
        self.assertTrue(verify_totp(secret, "89005924", digits=8, timestamp=1234567890))
        uri = parse_otpauth(f"otpauth://totp/Acme:alice@x.test?secret={secret}&issuer=Acme&digits=6&period=30")
        self.assertEqual(uri["issuer"], "Acme")
        self.assertEqual(uri["account"], "alice@x.test")

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            ap = root / "t.yaml"
            ap.write_text("name: t\nsteps:\n  - log: hi\n", encoding="utf-8")
            ctx = FlowContext(
                settings=Settings(home=root), adapter=load_adapter(ap), store=None,
                run_id="r1", attempt=1, email="a@x.test", password="pw",
                mailbox=None, mail_provider=None, profile={}, profile_dir=root,
                proxy=None, artifacts_dir=root,
            )
            buf = io.StringIO()
            with contextlib.redirect_stderr(buf):
                code = _do_totp(ctx, {"secret": secret})
            self.assertEqual(ctx.vars["totp"], code)
            self.assertNotIn(code, buf.getvalue())

    def test_passkey_setup_cdp(self):
        from autoreg_pkg.totp import setup_virtual_passkey
        cdp = mock.Mock()
        cdp.send.side_effect = [None, {"authenticatorId": "auth-1"}]
        page = mock.Mock()
        page.context.new_cdp_session.return_value = cdp
        res = setup_virtual_passkey(page)
        self.assertEqual(res["authenticatorId"], "auth-1")
        self.assertEqual(cdp.send.call_args_list[0][0][0], "WebAuthn.enable")

    def test_store_session_totp_rotate_key_and_txt_export(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            settings = Settings(home=root)
            store = Store(settings)
            try:
                aid = store.upsert_account(
                    service="v2", email="alice@v2.test", password="pw-v2",
                    status="verified", proxy_secret="http://u:p@1.2.3.4:8080",
                )
                store.set_session_state(aid, {"cookies": [{"name": "sid", "value": "xyz"}], "session_storage": {"https://x.test": {"k": "v"}}})
                store.set_totp_secret(aid, "JBSWY3DPEHPK3PXP")
                pub = store.get_account(aid).public()
                self.assertTrue(pub["has_session_state"])
                self.assertTrue(pub["has_totp"])
                self.assertNotIn("JBSWY3DPEHPK3PXP", json.dumps(pub))

                old_key = settings.paths.key.read_bytes()
                rot = store.rotate_key()
                self.assertEqual(rot["rotated_accounts"], 1)
                self.assertNotEqual(settings.paths.key.read_bytes(), old_key)
                self.assertEqual(store.get_password(aid), "pw-v2")
                self.assertEqual(store.get_proxy(aid), "http://u:p@1.2.3.4:8080")
                self.assertEqual(store.get_totp_secret(aid), "JBSWY3DPEHPK3PXP")
                self.assertEqual(store.get_session_state(aid)["cookies"][0]["value"], "xyz")

                txt_path = root / "out.txt"
                store.export(txt_path, include_secrets=True)
                self.assertEqual(txt_path.read_text(encoding="utf-8").strip(), "alice@v2.test----pw-v2")
            finally:
                store.close()

    def test_html_report_xss_safe_and_redacted(self):
        from autoreg_pkg.report import generate_html_report
        with tempfile.TemporaryDirectory() as tmp:
            out = generate_html_report(
                {
                    "run_id": "r-v2", "service": "svc<script>", "total": 2,
                    "success": 1, "verified": 1, "failed": 1,
                    "results": [
                        {"task": "t1", "email": "a@x.test", "status": "verified", "ok": True, "self_heals": 2},
                        {"task": "t2", "email": "b@x.test", "status": "failed", "ok": False, "kind": "proxy",
                         "error": "fail http://alice:topsecret@1.2.3.4:8080 <b>x</b>"},
                    ],
                },
                out_path=Path(tmp) / "report.html",
            )
            html_txt = out.read_text(encoding="utf-8")
            self.assertNotIn("<script>", html_txt)
            self.assertNotIn("topsecret", html_txt)
            self.assertIn("66.7%" if False else "50.0%", html_txt)
            self.assertIn("Self-Heals", html_txt)

    def test_schema_matches_actions_and_new_mail_proxy_tools(self):
        from autoreg_pkg.flow import ALL_ACTIONS
        from autoreg_pkg.mail import AgentMailProvider, MailCxProvider
        from autoreg_pkg.proxy import tls_fingerprint
        from autoreg_pkg.schema import build_adapter_schema
        import autoreg_mcp

        schema = build_adapter_schema()
        self.assertEqual(schema["$schema"], "https://json-schema.org/draft/2020-12/schema")
        enum_actions = set(schema["properties"]["steps"]["items"]["oneOf"][0]["properties"]["action"]["enum"])
        self.assertEqual(enum_actions, ALL_ACTIONS)

        am = AgentMailProvider({"key": "am-k"})
        with mock.patch("autoreg_pkg.mail._http_json", side_effect=[
            {"inbox_id": "inb-1", "email": "bot@agentmail.to"},
            {"messages": [{"message_id": "m1", "from": {"address": "a@b.test"}, "subject": "Hi", "text": "Code 112233"}]},
        ]):
            box = am.create()
            self.assertEqual(box.address, "bot@agentmail.to")
            self.assertEqual(len(am.messages(box)), 1)

        mcx = MailCxProvider({"key": "tm_live_x", "domain": "uqu.me"})
        mbox = mcx.create()
        self.assertTrue(mbox.address.endswith("@uqu.me"))
        resp_204 = mock.Mock(status_code=204, content=b"")
        with mock.patch("requests.get", return_value=resp_204):
            self.assertEqual(mcx.messages(mbox), [])

        fake_tls = mock.Mock(status_code=200)
        fake_tls.json.return_value = {"ip": "9.9.9.9", "tls": {"version": "TLSv1.3", "ja4": "t13d_ok"}, "http2": {"akamai_fingerprint_hash": "h2ok"}}
        with mock.patch("curl_cffi.requests.get", return_value=fake_tls):
            fp = tls_fingerprint(None)
        self.assertEqual(fp["ja4"], "t13d_ok")
        self.assertEqual(fp["akamai_h2"], "h2ok")

        tools = {t["name"] for t in autoreg_mcp.handle_request({"jsonrpc": "2.0", "id": 9, "method": "tools/list"})["result"]["tools"]}
        self.assertEqual(len(tools), 10)
        self.assertTrue({"autoreg_schema", "autoreg_report", "autoreg_proxy_check"} <= tools)


if __name__ == "__main__":
    unittest.main()
