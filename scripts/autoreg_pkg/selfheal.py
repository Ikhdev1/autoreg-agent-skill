"""Zero-LLM ARIA snapshot self-healing selector engine + persistent cache.

When a step locator times out in browser mode:
1. Try a previously healed selector cached in `<home>/selector_cache.json`.
2. Capture a compact Playwright YAML ARIA snapshot (`role "name" [ref=eN]`),
   rank candidates deterministically by token overlap + action-role affinity.
3. Optionally call a configured OpenAI-compatible LLM endpoint only when
   `self_heal: {llm: true}` is explicitly enabled (sends compact ARIA lines,
   never full HTML).
4. Persist the winning locator spec so future runs execute at zero overhead.
"""
from __future__ import annotations

import json
import re
import threading
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .util import now_iso, redact

_LOCK = threading.Lock()

_ARIA_LINE = re.compile(
    r'^\s*-\s+([a-z][a-z0-9_-]*)(?:\s+"([^"]+)")?(?:[^\n]*?\[ref=([A-Za-z0-9_-]+)\])?',
    re.I,
)
_WORD_RE = re.compile(r"[a-zA-Z0-9\u0400-\u04ff]{2,}")
_NOISE_TOKENS = {
    "input", "button", "div", "span", "form", "type", "name", "class",
    "id", "data", "testid", "aria", "label", "placeholder", "css", "xpath",
    "role", "true", "false", "submit", "text", "value", "nth", "first", "last",
}

_ACTION_ROLES: dict[str, set[str]] = {
    "click": {"button", "link", "checkbox", "radio", "tab", "menuitem", "switch", "option"},
    "fill": {"textbox", "searchbox", "combobox", "spinbutton"},
    "fill_native": {"textbox", "searchbox", "combobox", "spinbutton"},
    "type": {"textbox", "searchbox", "combobox", "spinbutton"},
    "press": {"textbox", "searchbox", "combobox", "button", "link"},
    "check": {"checkbox", "switch", "radio"},
    "uncheck": {"checkbox", "switch"},
    "select": {"combobox", "listbox"},
    "wait_for": {"button", "link", "textbox", "heading", "status", "alert", "dialog", "region"},
}


@dataclass(frozen=True)
class AriaCandidate:
    role: str
    name: str
    ref: str | None = None

    def to_locator_spec(self) -> dict[str, Any]:
        spec: dict[str, Any] = {"role": self.role}
        if self.name:
            spec["name"] = self.name
        return spec


def parse_aria_snapshot(snapshot: str) -> list[AriaCandidate]:
    """Parse Playwright YAML ARIA snapshot lines into interactive candidates."""
    out: list[AriaCandidate] = []
    seen: set[tuple[str, str]] = set()
    for line in (snapshot or "").splitlines():
        m = _ARIA_LINE.match(line)
        if not m:
            continue
        role = m.group(1).lower()
        name = (m.group(2) or "").strip()
        ref = m.group(3)
        if not name and role not in {"textbox", "searchbox", "combobox", "checkbox"}:
            continue
        key = (role, name.lower())
        if key in seen:
            continue
        seen.add(key)
        out.append(AriaCandidate(role=role, name=name, ref=ref))
    return out


def extract_hints(target: Any, params: dict[str, Any] | None = None) -> list[str]:
    """Extract meaningful search tokens from a failed selector and step params."""
    parts: list[str] = []
    if params:
        for key in ("heal_hint", "hint", "label", "description", "placeholder", "name"):
            val = params.get(key)
            if isinstance(val, str) and val.strip():
                parts.append(val)
    if isinstance(target, str):
        parts.append(target)
    elif isinstance(target, dict):
        for val in target.values():
            if isinstance(val, str):
                parts.append(val)
    tokens: list[str] = []
    seen: set[str] = set()
    for part in parts:
        # Split kebab/snake/camel-ish words cleanly.
        expanded = re.sub(r"([a-z])([A-Z])", r"\1 \2", part)
        for tok in _WORD_RE.findall(expanded.lower()):
            if tok in _NOISE_TOKENS or tok in seen:
                continue
            seen.add(tok)
            tokens.append(tok)
    return tokens


def rank_candidates(
    candidates: list[AriaCandidate],
    *,
    action: str,
    hints: list[str],
    limit: int = 5,
) -> list[tuple[float, AriaCandidate]]:
    """Score ARIA candidates by role affinity and lexical overlap with hints."""
    preferred_roles = _ACTION_ROLES.get(action, set())
    scored: list[tuple[float, AriaCandidate]] = []
    for cand in candidates:
        name_low = cand.name.lower()
        role_score = 1.5 if cand.role in preferred_roles else 0.0
        if preferred_roles and cand.role not in preferred_roles and not hints:
            continue
        name_tokens = set(_WORD_RE.findall(name_low))
        overlap = 0.0
        for h in hints:
            if h in name_tokens:
                overlap += 3.0
            elif h in name_low:
                overlap += 1.8
            elif cand.role == h:
                overlap += 1.0
        if hints and overlap == 0.0:
            continue
        score = role_score + overlap
        if score > 0.0:
            scored.append((score, cand))
    scored.sort(key=lambda item: (-item[0], len(item[1].name)))
    return scored[:limit]


class SelectorCache:
    """Thread-safe JSON cache mapping adapter steps to healed locator specs."""

    def __init__(self, path: Path):
        self.path = Path(path)

    def _load(self) -> dict[str, Any]:
        if not self.path.is_file():
            return {}
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
            return data if isinstance(data, dict) else {}
        except (OSError, ValueError):
            return {}

    def key(self, adapter_name: str, step_index: int, action: str, target: Any) -> str:
        raw = json.dumps(target, sort_keys=True, ensure_ascii=False)
        return f"{adapter_name}::{step_index}::{action}::{raw}"

    def get(self, key: str) -> dict[str, Any] | None:
        with _LOCK:
            entry = self._load().get(key)
        if isinstance(entry, dict) and isinstance(entry.get("locator"), dict):
            return dict(entry["locator"])
        return None

    def put(self, key: str, locator_spec: dict[str, Any], *, method: str = "aria") -> None:
        with _LOCK:
            data = self._load()
            data[key] = {
                "locator": locator_spec,
                "method": method,
                "healed_at": now_iso(),
            }
            self.path.parent.mkdir(parents=True, exist_ok=True)
            self.path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def capture_aria_snapshot(ctx: Any, *, max_chars: int = 8000) -> str:
    """Read a compact YAML ARIA snapshot from the active session or page."""
    if ctx.session is not None and hasattr(ctx.session, "aria_snapshot"):
        snap = ctx.session.aria_snapshot(max_chars=max_chars)
        if snap:
            return snap
    page = ctx.page
    if page is None:
        return ""
    try:
        if hasattr(page, "aria_snapshot"):
            return str(page.aria_snapshot() or "")[:max_chars]
        return str(page.locator("body").aria_snapshot() or "")[:max_chars]
    except Exception:
        return ""


def cache_for(ctx: Any) -> SelectorCache:
    return SelectorCache(ctx.settings.home / "selector_cache.json")


def self_heal_enabled(ctx: Any, params: dict[str, Any]) -> bool:
    if params.get("self_heal") is not None:
        val = params["self_heal"]
        return bool(val.get("enabled", True)) if isinstance(val, dict) else bool(val)
    adapter_cfg = ctx.adapter.get("self_heal")
    if adapter_cfg is not None:
        return bool(adapter_cfg.get("enabled", True)) if isinstance(adapter_cfg, dict) else bool(adapter_cfg)
    return bool(ctx.settings.get("self_heal.enabled", True))


def candidate_specs(
    ctx: Any,
    *,
    step_index: int,
    action: str,
    target: Any,
    params: dict[str, Any],
) -> list[tuple[str, dict[str, Any]]]:
    """Return ordered `(method, locator_spec)` recovery candidates."""
    out: list[tuple[str, dict[str, Any]]] = []
    cache = cache_for(ctx)
    ck = cache.key(ctx.adapter.name, step_index, action, target)
    cached = cache.get(ck)
    if cached:
        out.append(("cache", cached))

    snapshot = capture_aria_snapshot(ctx)
    if snapshot:
        cands = parse_aria_snapshot(snapshot)
        hints = extract_hints(target, params)
        for _score, cand in rank_candidates(cands, action=action, hints=hints, limit=4):
            spec = cand.to_locator_spec()
            if spec != cached:
                out.append(("aria", spec))

        # Optional LLM fallback strictly when opted in.
        heal_cfg = params.get("self_heal") if isinstance(params.get("self_heal"), dict) else (
            ctx.adapter.get("self_heal") if isinstance(ctx.adapter.get("self_heal"), dict) else {}
        )
        if heal_cfg.get("llm") and not out:
            llm_spec = _llm_pick(ctx, action, target, cands[:40], params)
            if llm_spec:
                out.append(("llm", llm_spec))
    return out


def _llm_pick(
    ctx: Any,
    action: str,
    target: Any,
    candidates: list[AriaCandidate],
    params: dict[str, Any],
) -> dict[str, Any] | None:
    if not candidates:
        return None
    try:
        from .flow import _vision_client
        client = _vision_client(ctx)
        lines = [f"{i}: role={c.role!r} name={c.name!r}" for i, c in enumerate(candidates, 1)]
        prompt = (
            f"A browser automation step failed. Action: {action}. Failed target: {target}. "
            f"Hint: {params.get('heal_hint') or params.get('label') or ''}.\n"
            "Reply with ONLY the integer index of the matching element, or 0 if none:\n"
            + "\n".join(lines)
        )
        if not hasattr(client, "complete_text"):
            return None
        reply = str(client.complete_text(prompt)).strip()
        m = re.search(r"\b(\d+)\b", reply)
        if not m:
            return None
        idx = int(m.group(1))
        if 1 <= idx <= len(candidates):
            return candidates[idx - 1].to_locator_spec()
    except Exception as exc:
        ctx.log(f"  self-heal llm skipped: {redact(exc)}")
    return None
