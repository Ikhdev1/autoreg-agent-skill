"""JSON Schema (Draft 2020-12) generator for Autoreg YAML adapters."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from .flow import ALL_ACTIONS, BROWSER_ACTIONS, PROTOCOL_ACTIONS

SCHEMA_URL = "https://json-schema.org/draft/2020-12/schema"
CANONICAL_SCHEMA_URL = "https://raw.githubusercontent.com/Ikhdev1/autoreg-agent-skill/main/schemas/adapter.schema.json"


def build_adapter_schema() -> dict[str, Any]:
    """Generate the canonical Draft 2020-12 JSON Schema synced with flow.py actions."""
    all_actions = sorted(ALL_ACTIONS)
    step_object: dict[str, Any] = {
        "oneOf": [
            {
                "type": "object",
                "required": ["action"],
                "properties": {
                    "action": {"type": "string", "enum": all_actions},
                    "target": {"oneOf": [{"type": "string"}, {"type": "object"}]},
                    "selector": {"oneOf": [{"type": "string"}, {"type": "object"}]},
                    "locator": {"oneOf": [{"type": "string"}, {"type": "object"}]},
                    "value": {},
                    "text": {"type": "string"},
                    "url": {"type": "string"},
                    "method": {"type": "string", "enum": ["GET", "POST", "PUT", "PATCH", "DELETE", "HEAD"]},
                    "headers": {"type": "object"},
                    "json": {},
                    "data": {},
                    "params": {"type": "object"},
                    "as": {"type": "string"},
                    "save": {"type": "string"},
                    "timeout": {"type": "number", "minimum": 0},
                    "optional": {"type": "boolean"},
                    "human": {"type": "boolean"},
                    "heal_hint": {"type": "string"},
                    "self_heal": {"oneOf": [{"type": "boolean"}, {"type": "object"}]},
                    "when": {},
                    "unless": {},
                    "retry": {
                        "oneOf": [
                            {"type": "integer", "minimum": 0},
                            {
                                "type": "object",
                                "properties": {
                                    "times": {"type": "integer", "minimum": 0},
                                    "delay": {"type": "number", "minimum": 0},
                                },
                            },
                        ]
                    },
                },
                "additionalProperties": True,
            },
            {
                "type": "object",
                "minProperties": 1,
                "propertyNames": {
                    "enum": sorted(
                        ALL_ACTIONS | {"as", "when", "unless", "retry", "optional", "timeout", "heal_hint", "self_heal"}
                    )
                },
                "additionalProperties": True,
            },
        ]
    }

    return {
        "$schema": SCHEMA_URL,
        "$id": CANONICAL_SCHEMA_URL,
        "title": "Autoreg YAML Adapter",
        "description": (
            f"Declarative signup/onboarding workflow adapter for Autoreg v2.0.0. "
            f"Browser actions: {', '.join(sorted(BROWSER_ACTIONS))}. "
            f"Protocol actions: {', '.join(sorted(PROTOCOL_ACTIONS))}."
        ),
        "type": "object",
        "required": ["name", "steps"],
        "properties": {
            "name": {"type": "string", "minLength": 1, "description": "Unique adapter/service identifier."},
            "mode": {"type": "string", "enum": ["browser", "protocol"], "default": "browser"},
            "engine": {
                "type": "string",
                "enum": ["auto", "camoucat", "camoufox", "cloakbrowser", "invisible", "patchright", "playwright", "cdp"],
            },
            "stealth": {"type": "boolean", "default": False},
            "attempts": {"type": "integer", "minimum": 1, "maximum": 10},
            "tracing": {"type": "string", "enum": ["off", "on", "retain-on-failure"], "default": "off"},
            "hooks": {"type": "string", "description": "Relative path to a Python hooks file."},
            "vars": {"type": "object", "additionalProperties": True},
            "self_heal": {
                "oneOf": [
                    {"type": "boolean"},
                    {
                        "type": "object",
                        "properties": {
                            "enabled": {"type": "boolean", "default": True},
                            "llm": {"type": "boolean", "default": False},
                        },
                        "additionalProperties": True,
                    },
                ]
            },
            "identity": {
                "type": "object",
                "properties": {
                    "os": {"type": "string", "enum": ["windows", "macos", "linux"]},
                    "seed": {"type": "string"},
                    "profile": {"type": "string"},
                    "locale": {"type": "string"},
                    "timezone": {"type": "string"},
                    "languages": {"type": "array", "items": {"type": "string"}},
                },
                "additionalProperties": True,
            },
            "mail": {"oneOf": [{"type": "string"}, {"type": "object"}]},
            "sms": {"oneOf": [{"type": "string"}, {"type": "object"}]},
            "captcha": {"oneOf": [{"type": "string"}, {"type": "object"}]},
            "proxy": {"oneOf": [{"type": "string"}, {"type": "object"}]},
            "protocol": {
                "type": "object",
                "properties": {
                    "impersonate": {"type": "string"},
                    "headers": {"type": "object"},
                },
                "additionalProperties": True,
            },
            "vision": {"oneOf": [{"type": "string"}, {"type": "object"}]},
            "stt": {"oneOf": [{"type": "string"}, {"type": "object"}]},
            "steps": {"type": "array", "minItems": 1, "items": step_object},
            "verify": {
                "oneOf": [
                    {"type": "array", "items": step_object},
                    {
                        "type": "object",
                        "properties": {
                            "steps": {"type": "array", "items": step_object},
                        },
                        "additionalProperties": True,
                    },
                ]
            },
        },
        "additionalProperties": True,
    }


def export_adapter_schema(out_path: str | Path | None = None) -> dict[str, Any]:
    schema = build_adapter_schema()
    if out_path is not None:
        p = Path(out_path)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(schema, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return schema
