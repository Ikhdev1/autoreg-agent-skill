#!/usr/bin/env python3
"""Zero-dependency stdio MCP server exposing autoreg tools to AI agents.

Run:
  python scripts/autoreg_mcp.py
"""
from __future__ import annotations

import contextlib
import io
import json
import sys
from pathlib import Path
from typing import Any

SCRIPTS_DIR = Path(__file__).resolve().parent
SKILL_DIR = SCRIPTS_DIR.parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from autoreg_pkg import __version__  # noqa: E402
from autoreg_pkg.cli import _adapter_path, _copy_templates, cmd_doctor  # noqa: E402
from autoreg_pkg.config import ensure_home, load_settings, resolve_home  # noqa: E402
from autoreg_pkg.flow import load_adapter  # noqa: E402
from autoreg_pkg.proxy import parse_proxy  # noqa: E402
from autoreg_pkg.runner import run_batch  # noqa: E402
from autoreg_pkg.store import Store  # noqa: E402
from autoreg_pkg.util import ConfigError, friendly_exc  # noqa: E402

PROTOCOL_VERSION = "2026-07-28"
SUPPORTED_PROTOCOLS = ("2026-07-28", "2025-11-25", "2025-06-18", "2024-11-05")

TOOLS: list[dict[str, Any]] = [
    {
        "name": "autoreg_doctor",
        "description": "Check autoreg environment, browser engines, store, and optional solver/exit balances.",
        "annotations": {"readOnlyHint": True},
        "inputSchema": {
            "type": "object",
            "properties": {
                "home": {"type": "string", "description": "Project directory or .autoreg path"},
                "probe": {"type": "boolean", "default": False},
                "check_balances": {"type": "boolean", "default": False},
            },
        },
    },
    {
        "name": "autoreg_init",
        "description": "Initialize .autoreg/ workspace with config.yaml, Fernet key, and adapter templates.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "home": {"type": "string", "description": "Project directory or .autoreg path"},
                "force": {"type": "boolean", "default": False},
            },
        },
    },
    {
        "name": "autoreg_recon",
        "description": "Inspect a signup URL: detect protections/auth stack/CAPTCHA sitekey and emit report.md + skeleton.yaml.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "url": {"type": "string"},
                "home": {"type": "string"},
                "engine": {"type": "string", "default": "auto"},
                "headed": {"type": "boolean", "default": False},
                "settle": {"type": "number", "default": 3.0},
                "proxy": {"type": "string"},
            },
            "required": ["url"],
        },
    },
    {
        "name": "autoreg_adapters_validate",
        "description": "Validate one adapter YAML file or all bundled/project adapters.",
        "annotations": {"readOnlyHint": True},
        "inputSchema": {
            "type": "object",
            "properties": {
                "path": {"type": "string"},
                "all": {"type": "boolean", "default": False},
                "home": {"type": "string"},
            },
        },
    },
    {
        "name": "autoreg_run",
        "description": "Execute a signup adapter (supports dry_run, count, concurrency, engine, proxy, vars, max_failures).",
        "inputSchema": {
            "type": "object",
            "properties": {
                "adapter": {"type": "string"},
                "home": {"type": "string"},
                "count": {"type": "integer", "default": 1},
                "concurrency": {"type": "integer", "default": 1},
                "engine": {"type": "string"},
                "headed": {"type": "boolean", "default": False},
                "proxy": {"type": "string"},
                "dry_run": {"type": "boolean", "default": False},
                "no_verify": {"type": "boolean", "default": False},
                "vars": {"type": "object"},
                "max_failures": {"type": "integer"},
                "trace": {"type": "string", "enum": ["off", "on", "retain-on-failure"]},
            },
            "required": ["adapter"],
        },
    },
    {
        "name": "autoreg_verify",
        "description": "Re-verify one stored account or all matching accounts without exposing passwords.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "adapter": {"type": "string"},
                "home": {"type": "string"},
                "account": {"type": "integer"},
                "all": {"type": "boolean", "default": False},
                "status": {"type": "string"},
                "engine": {"type": "string"},
                "headed": {"type": "boolean", "default": False},
            },
            "required": ["adapter"],
        },
    },
    {
        "name": "autoreg_accounts",
        "description": "Inspect accounts (list/show), run history (runs), or aggregate stats (never returns secrets).",
        "annotations": {"readOnlyHint": True},
        "inputSchema": {
            "type": "object",
            "properties": {
                "action": {"type": "string", "enum": ["list", "show", "stats", "runs"], "default": "list"},
                "home": {"type": "string"},
                "service": {"type": "string"},
                "status": {"type": "string"},
                "account_id": {"type": "integer"},
                "limit": {"type": "integer", "default": 50},
            },
        },
    },
    {
        "name": "autoreg_schema",
        "description": "Return the canonical Draft 2020-12 JSON Schema for Autoreg YAML adapters.",
        "annotations": {"readOnlyHint": True},
        "inputSchema": {"type": "object", "properties": {}},
    },
    {
        "name": "autoreg_report",
        "description": "Generate a standalone dark-mode HTML batch report for a run_id and return summary metrics.",
        "annotations": {"readOnlyHint": True},
        "inputSchema": {
            "type": "object",
            "properties": {
                "run_id": {"type": "string"},
                "home": {"type": "string"},
                "out": {"type": "string"},
            },
            "required": ["run_id"],
        },
    },
    {
        "name": "autoreg_proxy_check",
        "description": "Probe proxy exit IP/geo (HTTPS-first) and optional JA4/JA3N/Akamai HTTP/2 TLS fingerprint.",
        "annotations": {"readOnlyHint": True},
        "inputSchema": {
            "type": "object",
            "properties": {
                "proxy": {"type": "string", "description": "Optional proxy URL (direct if omitted)"},
                "tls_fingerprint": {"type": "boolean", "default": False},
                "impersonate": {"type": "string", "default": "chrome"},
            },
        },
    },
]


def _call_tool(name: str, args: dict[str, Any]) -> Any:
    home_arg = args.get("home")

    if name == "autoreg_doctor":
        import argparse
        buf = io.StringIO()
        ns = argparse.Namespace(
            home=home_arg,
            probe=bool(args.get("probe", False)),
            check_balances=bool(args.get("check_balances", False)),
            json=True,
        )
        with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(io.StringIO()):
            cmd_doctor(ns)
        return json.loads(buf.getvalue())

    if name == "autoreg_init":
        home = resolve_home(home_arg)
        settings = ensure_home(home, create_config=True, force=bool(args.get("force", False)))
        copied = _copy_templates(home)
        return {"home": str(home), "config": str(settings.paths.config), "templates": copied}

    if name == "autoreg_recon":
        from autoreg_pkg.recon import recon
        settings = load_settings(home_arg)
        settings.paths.ensure()
        proxy = parse_proxy(args.get("proxy")) if args.get("proxy") else None
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            res = recon(
                settings, str(args["url"]),
                engine=str(args.get("engine") or "auto"),
                headed=bool(args.get("headed", False)),
                settle=float(args.get("settle", 3.0)),
                proxy=proxy,
            )
        return {
            "url": res.url,
            "out_dir": str(res.out_dir),
            "report": str(res.report),
            "skeleton": str(res.skeleton),
            "summary": res.summary,
        }

    if name == "autoreg_adapters_validate":
        settings = load_settings(home_arg)
        settings.paths.ensure()
        paths: list[Path] = []
        if args.get("all") or not args.get("path"):
            paths = (sorted(settings.paths.adapters.glob("*.yaml"))
                     + sorted((SKILL_DIR / "assets" / "adapters").glob("*.yaml")))
        else:
            paths = [_adapter_path(settings, str(args["path"]))]
        results = []
        for path in paths:
            try:
                adapter = load_adapter(path)
                results.append({"path": str(path), "name": adapter.name,
                                "mode": adapter.mode, "steps": len(adapter.steps), "ok": True})
            except Exception as exc:
                results.append({"path": str(path), "ok": False, "error": friendly_exc(exc)})
        return results

    if name == "autoreg_run":
        settings = load_settings(home_arg)
        settings.paths.ensure()
        adapter_path = _adapter_path(settings, str(args["adapter"]))
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            summary = run_batch(
                settings, adapter_path,
                count=int(args.get("count", 1)),
                concurrency=int(args.get("concurrency", 1)),
                engine=args.get("engine"),
                headed=bool(args.get("headed", False)),
                proxy=args.get("proxy"),
                dry_run=bool(args.get("dry_run", False)),
                no_verify=bool(args.get("no_verify", False)),
                var_overrides=dict(args.get("vars") or {}),
                max_consecutive_failures=args.get("max_failures"),
                trace=args.get("trace"),
            )
        return summary.as_dict()

    if name == "autoreg_verify":
        from autoreg_pkg.verify import verify_account, verify_all
        settings = load_settings(home_arg)
        settings.paths.ensure()
        adapter_path = _adapter_path(settings, str(args["adapter"]))
        adapter = load_adapter(adapter_path)
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            if args.get("all"):
                return verify_all(settings, adapter_path, engine=args.get("engine"),
                                  headed=bool(args.get("headed", False)),
                                  status=args.get("status"))
            account_id = args.get("account")
            if not account_id:
                raise ConfigError("autoreg_verify requires account or all=true")
            store = Store(settings)
            try:
                account = store.get_account(int(account_id))
                if not account:
                    raise ConfigError(f"Account {account_id} not found")
                return verify_account(settings, adapter, account, engine=args.get("engine"),
                                      headed=bool(args.get("headed", False)), store=store)
            finally:
                store.close()

    if name == "autoreg_accounts":
        settings = load_settings(home_arg)
        settings.paths.ensure()
        store = Store(settings)
        try:
            action = str(args.get("action") or "list")
            if action == "list":
                rows = store.list_accounts(service=args.get("service"), status=args.get("status"))
                return [a.public() for a in rows]
            if action == "show":
                account_id = args.get("account_id")
                if not account_id:
                    raise ConfigError("autoreg_accounts action=show requires account_id")
                acc = store.get_account(int(account_id))
                if not acc:
                    raise ConfigError(f"Account {account_id} not found")
                return acc.public()
            if action == "stats":
                return store.stats(service=args.get("service"))
            if action == "runs":
                return store.list_runs(
                    service=args.get("service"),
                    status=args.get("status"),
                    limit=int(args.get("limit", 50)),
                )
            raise ConfigError(f"Unknown accounts action {action!r}")
        finally:
            store.close()

    if name == "autoreg_schema":
        from autoreg_pkg.schema import build_adapter_schema
        return build_adapter_schema()

    if name == "autoreg_report":
        from autoreg_pkg.report import generate_html_report
        settings = load_settings(home_arg)
        settings.paths.ensure()
        store = Store(settings)
        try:
            run_id = str(args["run_id"])
            rows = store.list_runs(run_id=run_id, limit=500)
            if not rows:
                raise ConfigError(f"No runs found for run_id={run_id!r}")
            service = rows[0].get("service") or "unknown"
            out_path = Path(args["out"]) if args.get("out") else (settings.paths.artifacts / run_id / "report.html")
            rp = generate_html_report({"run_id": run_id, "service": service, "total": len(rows)},
                                      out_path=out_path, runs=rows)
            return {"run_id": run_id, "service": service, "runs": len(rows), "report_html": str(rp)}
        finally:
            store.close()

    if name == "autoreg_proxy_check":
        from autoreg_pkg.proxy import probe, tls_fingerprint
        proxy = parse_proxy(args.get("proxy")) if args.get("proxy") else None
        out: dict[str, Any] = {"geo": probe(proxy)}
        if args.get("tls_fingerprint"):
            out["tls"] = tls_fingerprint(proxy, impersonate=str(args.get("impersonate") or "chrome"))
        return out

    raise ConfigError(f"Unknown tool {name!r}")


def handle_request(req: dict[str, Any]) -> dict[str, Any] | None:
    req_id = req.get("id")
    method = req.get("method")
    params = req.get("params") or {}

    if method == "notifications/initialized":
        return None
    if method == "ping":
        return {"jsonrpc": "2.0", "id": req_id, "result": {}}
    if method == "initialize":
        requested = str(params.get("protocolVersion") or "")
        negotiated = requested if requested in SUPPORTED_PROTOCOLS else PROTOCOL_VERSION
        return {
            "jsonrpc": "2.0",
            "id": req_id,
            "result": {
                "protocolVersion": negotiated,
                "capabilities": {"tools": {}},
                "serverInfo": {"name": "autoreg", "version": __version__},
            },
        }
    if method == "tools/list":
        return {"jsonrpc": "2.0", "id": req_id, "result": {"tools": TOOLS}}
    if method == "tools/call":
        tool_name = str(params.get("name") or "")
        arguments = params.get("arguments") or {}
        try:
            data = _call_tool(tool_name, arguments)
            result: dict[str, Any] = {
                "content": [{"type": "text", "text": json.dumps(data, ensure_ascii=False, indent=2, default=str)}],
                "isError": False,
            }
            if isinstance(data, dict):
                result["structuredContent"] = data
            return {"jsonrpc": "2.0", "id": req_id, "result": result}
        except Exception as exc:
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {
                    "content": [{"type": "text", "text": friendly_exc(exc)}],
                    "isError": True,
                },
            }
    if req_id is None:
        return None
    return {
        "jsonrpc": "2.0",
        "id": req_id,
        "error": {"code": -32601, "message": f"Method not found: {method}"},
    }


def main() -> int:
    for line in sys.stdin:
        raw = line.strip()
        if not raw:
            continue
        try:
            req = json.loads(raw)
        except json.JSONDecodeError as exc:
            resp = {"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": str(exc)}}
            sys.stdout.write(json.dumps(resp) + "\n")
            sys.stdout.flush()
            continue
        resp = handle_request(req)
        if resp is not None:
            sys.stdout.write(json.dumps(resp, ensure_ascii=False) + "\n")
            sys.stdout.flush()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
