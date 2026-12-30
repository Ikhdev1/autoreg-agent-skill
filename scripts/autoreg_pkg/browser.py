"""Browser launch with persistent, consistent identities.

Engine policy:
- `camoufox`     : Gecko anti-detect browser.  Best for fingerprint-sensitive
                   targets.  Gets a full generated fingerprint per profile.
- `cloakbrowser` : patched Chromium with persistent seed & optional geoip/humanize.
- `invisible`    : `invisible_playwright` C++ Firefox fingerprint engine.
- `patchright`   : patched Chromium (undetected Playwright fork).
- `playwright`   : stock Chromium, last resort.

All engines use a persistent `user_data_dir`, one per profile, so cookies and
local storage survive between the registration and the verification run.
"""
from __future__ import annotations

import importlib.util
import os
import platform
import sys
from pathlib import Path
from typing import Any

from .identity import (_seed_int, camoufox_fingerprint, chromium_args,
                       compare_fingerprint, init_script,
                       profile_fingerprint_check_js)
from .proxy import Proxy
from .util import AutoregError, ConfigError, redact

ENGINES = ("auto", "camoucat", "camoufox", "cloakbrowser", "invisible", "patchright", "playwright", "cdp")


class BrowserError(AutoregError):
    pass


def _find_camou_package(preferred: str | None = None) -> str | None:
    """Prefer `camoucat` (rebranded successor), fall back to legacy `camoufox`."""
    candidates = ("camoucat",) if preferred == "camoucat" else ("camoucat", "camoufox")
    for pkg in candidates:
        if importlib.util.find_spec(pkg):
            return pkg
    return None


def _camoufox_binary_candidates(root: Path) -> list[Path]:
    names = ["camoucat.exe", "camoufox.exe"] if sys.platform == "win32" else [
        "camoucat", "camoucat-bin", "Camoucat.app/Contents/MacOS/camoucat",
        "camoufox", "camoufox-bin", "Camoufox.app/Contents/MacOS/camoufox",
    ]
    candidates: list[Path] = []
    for name in names:
        candidates.extend(sorted(root.glob(f"browsers/official/*/{name}")))
        candidates.append(root / name)
        candidates.extend(sorted(root.glob(f"*/{name}")))
    return candidates


def _check_camou(preferred: str | None = None) -> tuple[bool, str]:
    pkg = _find_camou_package(preferred=preferred)
    if not pkg:
        if preferred == "camoucat":
            return False, "camoucat package not installed (pip install camoucat)"
        return False, "camoucat/camoufox package not installed (pip install camoucat)"
    try:
        # Do not call camoufox_path/installed_verstr: they can trigger the
        # multiversion cleanup. Just look for the binary under INSTALL_DIR.
        import json as _json
        roots: list[Path] = []
        for env_key in ("CAMOUCAT_INSTALL_DIR", "CAMOUFOX_INSTALL_DIR"):
            val = os.getenv(env_key)
            if val:
                roots.append(Path(val).expanduser())
        pkgman = __import__(f"{pkg}.pkgman", fromlist=["INSTALL_DIR"])
        roots.append(Path(pkgman.INSTALL_DIR))
        for root in roots:
            for candidate in _camoufox_binary_candidates(root):
                if candidate.is_file():
                    detail = f"{pkg} " + candidate.parent.name
                    version_file = candidate.parent / "version.json"
                    if not version_file.is_file() and candidate.parent == root:
                        version_file = root / "version.json"
                    if version_file.is_file():
                        try:
                            data = _json.loads(version_file.read_text(encoding="utf-8"))
                            version = f"{data.get('version', '')} {data.get('release', '')}".strip()
                            if version:
                                detail = f"{pkg} " + version
                        except Exception:
                            pass
                    return True, detail
        return False, f"{pkg} browser not fetched (run: python -m {pkg} fetch)"
    except Exception as exc:
        return False, f"{pkg} check failed: {redact(exc)}"


def engine_available(engine: str) -> tuple[bool, str]:
    if engine in {"camoucat", "camoufox"}:
        return _check_camou(preferred="camoucat" if engine == "camoucat" else None)
    if engine == "cdp":
        cdp_url = os.getenv("AUTOREG_CDP_URL", "").strip()
        if not importlib.util.find_spec("playwright"):
            return False, "playwright required for --engine cdp"
        if not cdp_url:
            return False, "set AUTOREG_CDP_URL (e.g. ws://127.0.0.1:9222) for --engine cdp"
        return True, f"cdp {cdp_url}"
    if engine == "cloakbrowser":
        if not importlib.util.find_spec("cloakbrowser"):
            return False, "cloakbrowser not installed (pip install cloakbrowser)"
        try:
            import cloakbrowser
            info = cloakbrowser.binary_info()
            ver = str(info.get("version") or "").strip()
            if info.get("installed"):
                return True, f"cloakbrowser {ver}".strip()
            return False, "cloakbrowser binary not fetched (downloads on first launch)"
        except Exception as exc:
            return False, f"cloakbrowser check failed: {redact(exc)}"
    if engine == "patchright":
        found = importlib.util.find_spec("patchright") is not None
        return found, "patchright installed" if found else "patchright not installed"
    if engine == "playwright":
        found = importlib.util.find_spec("playwright") is not None
        return found, "playwright installed" if found else "playwright not installed"
    if engine == "invisible":
        if not importlib.util.find_spec("invisible_playwright"):
            return False, "invisible_playwright not installed (pip install invisible-playwright)"
        try:
            # Never call ensure_binary() in availability checks: it downloads ~250 MB.
            from invisible_core.download import active_seal, cache_dir_for_seal
            seal = active_seal()
            asset = seal.asset_for(sys.platform, platform.machine())
            version_dir = cache_dir_for_seal(seal)
            entry = version_dir / asset.entry_rel
            if entry.is_file():
                ver = getattr(seal, "tag", "") or version_dir.name
                return True, f"invisible_playwright {ver}".strip()
            return False, "invisible_playwright binary not fetched (run: python -m invisible_playwright fetch)"
        except Exception as exc:
            return False, f"invisible_playwright binary not ready: {redact(exc)}"
    if engine == "auto":
        for candidate in ("patchright", "camoufox", "cloakbrowser", "invisible", "playwright"):
            ok, _ = engine_available(candidate)
            if ok:
                return True, f"auto -> {candidate}"
        return False, "no browser engine available"
    return False, f"unknown engine {engine!r}"


def resolve_engine(engine: str | None, *, stealth: bool = False) -> str:
    engine = (engine or "auto").lower()
    if engine not in ENGINES:
        raise ConfigError(f"Unknown engine {engine!r}; use {', '.join(ENGINES)}")
    if engine == "auto":
        order = (
            ("camoufox", "cloakbrowser", "invisible", "patchright", "playwright")
            if stealth
            else ("patchright", "cloakbrowser", "camoufox", "invisible", "playwright")
        )
        for candidate in order:
            ok, _ = engine_available(candidate)
            if ok:
                return candidate
        raise BrowserError("No browser engine available. Install patchright or camoufox.")
    ok, detail = engine_available(engine)
    if not ok:
        raise BrowserError(f"Engine {engine} is unavailable: {detail}")
    return engine


class BrowserSession:
    def __init__(self, *, profile: dict[str, Any], profile_dir: Path,
                 proxy: Proxy | None = None, engine: str | None = None,
                 headed: bool = False, stealth: bool = False,
                 har_path: Path | None = None, humanize: bool = True,
                 timeout_step: float = 20.0, timeout_nav: float = 45.0,
                 cdp_url: str | None = None):
        self.profile = profile
        self.profile_dir = Path(profile_dir)
        self.proxy = proxy
        self.cdp_url = cdp_url or os.getenv("AUTOREG_CDP_URL", "").strip() or None
        self.engine = resolve_engine(engine, stealth=stealth)
        self.headed = headed
        self.har_path = har_path
        self.humanize = humanize
        self.timeout_step = timeout_step
        self.timeout_nav = timeout_nav
        self.context: Any = None
        self.page: Any = None
        self._cf_cm: Any = None
        self._pw: Any = None
        self._browser: Any = None
        self._closed = False

    # -- lifecycle -------------------------------------------------------
    def __enter__(self) -> "BrowserSession":
        self.profile_dir.mkdir(parents=True, exist_ok=True)
        if self.engine in {"camoucat", "camoufox"}:
            self._start_camoufox()
        elif self.engine == "cloakbrowser":
            self._start_cloakbrowser()
        elif self.engine == "invisible":
            self._start_invisible()
        elif self.engine == "cdp":
            self._start_cdp()
        else:
            self._start_chromium()
        pages = getattr(self.context, "pages", []) or []
        self.page = pages[0] if pages else self.context.new_page()
        self.page.set_default_timeout(int(self.timeout_step * 1000))
        self.page.set_default_navigation_timeout(int(self.timeout_nav * 1000))
        return self

    def _start_camoufox(self) -> None:
        pkg = _find_camou_package(preferred="camoucat" if self.engine == "camoucat" else None)
        if not pkg:
            raise BrowserError("camoucat/camoufox is not installed (run: pip install camoucat)")
        sync_mod = __import__(f"{pkg}.sync_api", fromlist=["Camoucat", "Camoufox"])
        launcher_cls = getattr(sync_mod, "Camoucat", None) or getattr(sync_mod, "Camoufox")
        config: dict[str, Any] = {}
        opts: dict[str, Any] = {
            "headless": not self.headed,
            "persistent_context": True,
            "user_data_dir": str(self.profile_dir),
            "os": self.profile["os"],
            "locale": self.profile["locale"],
            "timezone_id": self.profile["timezone"],
            "humanize": self.humanize,
            "block_webrtc": bool(self.proxy),
            "enable_cache": True,
            "i_know_what_im_doing": True,
            "config": config,
            "fingerprint": camoufox_fingerprint(self.profile),
            "window": (self.profile["viewport"]["width"], self.profile["viewport"]["height"]),
        }
        if self.proxy:
            opts["proxy"] = self.proxy.playwright()
        self._cf_cm = launcher_cls(**opts)
        self.context = self._cf_cm.__enter__()
        # The launcher normalizes generated geometry before passing it to Gecko.
        # Keep that expectation separate from both the raw identity and page readings.
        screen_keys = ("width", "height", "availWidth", "availHeight")
        if all(f"screen.{key}" in config for key in screen_keys):
            self.profile["camoufox_screen"] = {
                key: config[f"screen.{key}"] for key in screen_keys
            }

    def _start_cloakbrowser(self) -> None:
        import cloakbrowser
        viewport = self.profile["viewport"]
        opts: dict[str, Any] = {
            "user_data_dir": str(self.profile_dir),
            "headless": not self.headed,
            "locale": self.profile["locale"],
            "timezone": self.profile["timezone"],
            "humanize": self.humanize,
            "args": [f"--window-size={viewport['width']},{viewport['height']}"],
        }
        if self.proxy:
            opts["proxy"] = self.proxy.authenticated_url
            opts["geoip"] = True
        self.context = cloakbrowser.launch_persistent_context(**opts)

    def _start_invisible(self) -> None:
        import inspect
        from invisible_playwright import InvisiblePlaywright
        opts: dict[str, Any] = {
            "headless": not self.headed,
            "profile_dir": str(self.profile_dir),
            "locale": self.profile["locale"],
            "humanize": self.humanize,
        }
        # invisible-playwright 79.x strictly rejects non-Windows IANA timezones.
        # Let invisible_core auto-derive timezone from egress IP when proxied
        # unless geo explicitly supplied a timezone.
        if not self.proxy or self.profile.get("geo"):
            opts["timezone"] = self.profile["timezone"]
        if self.profile.get("seed"):
            try:
                sig = inspect.signature(InvisiblePlaywright.__init__)
                if "seed" in sig.parameters:
                    opts["seed"] = _seed_int(str(self.profile["seed"])) % (2**31 - 1)
            except (TypeError, ValueError):
                pass
        if self.proxy:
            opts["proxy"] = self.proxy.playwright()
        self._cf_cm = InvisiblePlaywright(**opts)
        self.context = self._cf_cm.__enter__()

    def _start_cdp(self) -> None:
        if not self.cdp_url:
            raise BrowserError("AUTOREG_CDP_URL is required for --engine cdp")
        from playwright.sync_api import sync_playwright
        self._pw = sync_playwright().start()
        try:
            self._browser = self._pw.chromium.connect_over_cdp(self.cdp_url)
            contexts = getattr(self._browser, "contexts", []) or []
            if contexts:
                self.context = contexts[0]
            else:
                ctx_opts: dict[str, Any] = {
                    "locale": self.profile["locale"],
                    "timezone_id": self.profile["timezone"],
                }
                if self.proxy:
                    ctx_opts["proxy"] = self.proxy.playwright()
                self.context = self._browser.new_context(**ctx_opts)
        except Exception as exc:
            try:
                self._pw.stop()
            except Exception:
                pass
            raise BrowserError(f"CDP connect failed ({redact(self.cdp_url)}): {redact(exc)}") from exc

    def _start_chromium(self) -> None:
        from .identity import host_os
        if self.profile["os"] != host_os() and self.profile.get("ua") in (None, "native"):
            raise BrowserError(
                f"Chromium cannot convincingly claim {self.profile['os']} on a {host_os()} host "
                "without a matching UA. Use --engine camoufox for cross-OS identities, "
                "or set identity.ua explicitly."
            )
        if self.engine == "patchright":
            from patchright.sync_api import sync_playwright
        else:
            from playwright.sync_api import sync_playwright
        self._pw = sync_playwright().start()
        browser_type = self._pw.chromium
        screen = self.profile["screen"]
        viewport = self.profile["viewport"]
        opts: dict[str, Any] = {
            "headless": not self.headed,
            "locale": self.profile["locale"],
            "timezone_id": self.profile["timezone"],
            "viewport": {"width": viewport["width"], "height": viewport["height"]},
            "screen": {"width": screen["width"], "height": screen["height"]},
            "device_scale_factor": screen["pixel_ratio"],
            "color_scheme": "light",
            "reduced_motion": "no-preference",
            "forced_colors": "none",
            "is_mobile": False,
            "has_touch": False,
            "args": chromium_args(self.profile, proxy=bool(self.proxy)),
            "ignore_default_args": ["--enable-automation"],
        }
        if self.profile.get("ua") not in (None, "native"):
            opts["user_agent"] = self.profile["ua"]
        if self.proxy:
            opts["proxy"] = self.proxy.playwright()
        if self.har_path:
            opts["record_har_path"] = str(self.har_path)
            opts["record_har_content"] = "embed"
            opts["record_har_mode"] = "full"
        candidates: list[dict[str, Any]] = [
            {"channel": "chromium"}, {}, {"channel": "chrome"},
        ]
        if self.engine == "playwright":
            exe = _find_playwright_chromium()
            if exe:
                candidates.append({"executable_path": str(exe)})
        last: Exception | None = None
        for extra in candidates:
            try:
                launch_opts = dict(opts)
                launch_opts.update(extra)
                self.context = browser_type.launch_persistent_context(
                    str(self.profile_dir), **launch_opts)
                break
            except Exception as exc:
                last = exc
                self.context = None
        if self.context is None:
            if self._pw:
                try:
                    self._pw.stop()
                except Exception:
                    pass
            raise BrowserError(f"Chromium launch failed: {redact(last)}")
        # Patchright deliberately ignores add_init_script; its profile is built
        # from native values instead.  Playwright applies the patches.
        if self.engine != "patchright":
            self.context.add_init_script(init_script(self.profile))
        # Init scripts only apply to pages created afterwards.  The persistent
        # context opens an initial about:blank page during launch; drop it so
        # the page used by the flow gets the patches.
        for old in list(getattr(self.context, "pages", []) or []):
            try:
                old.close()
            except Exception:
                pass

    def close(self) -> None:
        if self._closed:
            return
        self._closed = True
        if self._cf_cm is not None:
            try:
                self._cf_cm.__exit__(None, None, None)
            except Exception:
                pass
        elif self._browser is not None:
            try:
                self._browser.close()
            except Exception:
                pass
        elif self.context is not None:
            try:
                self.context.close()
            except Exception:
                pass
        if self._pw is not None:
            try:
                self._pw.stop()
            except Exception:
                pass

    def __exit__(self, *args: Any) -> None:
        self.close()

    # -- helpers ---------------------------------------------------------
    def goto(self, url: str, *, wait_until: str = "domcontentloaded",
             timeout: float | None = None) -> Any:
        return self.page.goto(url, wait_until=wait_until,
                              timeout=int((timeout or self.timeout_nav) * 1000))

    def screenshot(self, path: Path, *, full_page: bool = True) -> Path:
        path.parent.mkdir(parents=True, exist_ok=True)
        try:
            self.page.screenshot(path=str(path), full_page=full_page)
        except Exception:
            pass
        return path

    def content(self) -> str:
        try:
            return self.page.content()
        except Exception:
            return ""

    def aria_snapshot(self, *, max_chars: int = 8000) -> str:
        """Return compact YAML accessibility snapshot when supported by the engine."""
        try:
            if hasattr(self.page, "aria_snapshot"):
                snap = self.page.aria_snapshot()
            else:
                snap = self.page.locator("body").aria_snapshot()
            text = str(snap or "")
            return text[:max_chars]
        except Exception:
            return ""

    def actual_fingerprint(self) -> dict[str, Any]:
        return self.page.evaluate(profile_fingerprint_check_js())


def fpcheck(settings: Any, profile: dict[str, Any], *, engine: str = "auto",
            headed: bool = False, proxy: Proxy | None = None,
            profile_dir: Path | None = None) -> tuple[dict[str, Any], list[str], str]:
    """Launch, read the fingerprint from inside the page, compare to profile."""
    directory = profile_dir or (settings.paths.profiles / (profile["id"] + "-fpcheck"))
    with BrowserSession(profile=profile, profile_dir=directory, proxy=proxy,
                        engine=engine, headed=headed, humanize=False) as session:
        session.page.goto("data:text/html,<html><body style='font:14px sans-serif'>autoreg fp</body></html>")
        actual = session.actual_fingerprint()
        mismatches = compare_fingerprint(
            profile, actual,
            strict_screen=(session.engine not in {"invisible", "cloakbrowser"}),
            strict_hardware=(session.engine not in {"camoufox", "invisible", "cloakbrowser"}),
        )
        return actual, mismatches, session.engine


def system_report() -> dict[str, Any]:
    report: dict[str, Any] = {
        "python": platform.python_version(),
        "platform": platform.platform(),
        "engines": {},
        "optional": {},
    }
    for engine in ("camoucat", "camoufox", "cloakbrowser", "invisible", "patchright", "playwright", "cdp"):
        ok, detail = engine_available(engine)
        report["engines"][engine] = {"available": ok, "detail": detail}
    for mod in ("curl_cffi", "nodriver", "zendriver"):
        report["optional"][mod] = importlib.util.find_spec(mod) is not None
    return report


def _find_playwright_chromium() -> Path | None:
    """Fallback to a cached Playwright Chromium build if the bundled build is missing."""
    roots: list[Path] = []
    env_path = os.getenv("PLAYWRIGHT_BROWSERS_PATH")
    if env_path and env_path != "0":
        roots.append(Path(env_path).expanduser())
    if sys.platform == "win32":
        roots.append(Path(os.path.expandvars(r"%LOCALAPPDATA%\ms-playwright")))
        rels = ["chrome-win64/chrome.exe", "chrome-win/chrome.exe"]
    elif sys.platform == "darwin":
        roots.append(Path.home() / "Library" / "Caches" / "ms-playwright")
        rels = [
            "chrome-mac-arm64/Google Chrome for Testing.app/Contents/MacOS/Google Chrome for Testing",
            "chrome-mac/Chromium.app/Contents/MacOS/Chromium",
        ]
    else:
        roots.append(Path.home() / ".cache" / "ms-playwright")
        rels = ["chrome-linux64/chrome", "chrome-linux/chrome"]
    matches: list[Path] = []
    for base in roots:
        if not base.is_dir():
            continue
        for entry in sorted(base.glob("chromium-*")):
            for rel in rels:
                candidate = entry / rel
                if candidate.is_file():
                    matches.append(candidate)
    return matches[-1] if matches else None
