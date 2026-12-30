"""Self-contained dark-mode HTML batch report generator (zero external deps)."""
from __future__ import annotations

import html
import os
from pathlib import Path
from typing import Any

from .util import now_iso, redact

_BADGE_COLORS = {
    "verified": ("#064e3b", "#6ee7b7"),
    "success": ("#064e3b", "#6ee7b7"),
    "pending": ("#451a03", "#fcd34d"),
    "unverified": ("#3b0764", "#d8b4fe"),
    "created": ("#172554", "#93c5fd"),
    "failed": ("#450a0a", "#fca5a5"),
    "dry-run": ("#1e293b", "#cbd5e1"),
}


def _esc(val: Any) -> str:
    return html.escape(str("" if val is None else val), quote=True)


def _badge(status: str) -> str:
    st = (status or "unknown").lower()
    bg, fg = _BADGE_COLORS.get(st, ("#1e293b", "#e2e8f0"))
    return (
        f'<span class="badge" style="background:{bg};color:{fg};border-color:{fg}33">'
        f"{_esc(st)}</span>"
    )


def _rel_link(base_dir: Path, path_str: str | None, label: str) -> str:
    if not path_str:
        return ""
    p = Path(path_str)
    if not p.exists():
        return ""
    try:
        href = os.path.relpath(p, base_dir).replace("\\", "/")
    except ValueError:
        href = str(p).replace("\\", "/")
    return f'<a href="{_esc(href)}" target="_blank">{_esc(label)}</a>'


def generate_html_report(
    summary: dict[str, Any],
    *,
    out_path: Path,
    runs: list[dict[str, Any]] | None = None,
) -> Path:
    """Write a standalone HTML report (safe, XSS-escaped, secrets redacted)."""
    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    run_id = summary.get("run_id") or "run"
    service = summary.get("service") or "unknown"
    results = list(summary.get("results") or [])
    if not results and runs:
        for r in runs:
            meta = r.get("meta") or {}
            results.append({
                "task": f"#{r.get('id', '?')}",
                "email": r.get("email"),
                "status": r.get("status"),
                "ok": r.get("status") == "success",
                "kind": meta.get("kind"),
                "error": r.get("error"),
                "artifact_dir": r.get("artifact_dir"),
                "self_heals": meta.get("self_heals", 0),
            })

    total = int(summary.get("total") or len(results))
    success = int(summary.get("success") or sum(1 for r in results if r.get("ok")))
    verified = int(summary.get("verified") or sum(1 for r in results if r.get("status") == "verified"))
    pending = int(summary.get("pending") or sum(1 for r in results if r.get("status") == "pending"))
    failed = int(summary.get("failed") or sum(1 for r in results if r.get("status") == "failed" or r.get("ok") is False))
    heals = sum(int(r.get("self_heals") or 0) for r in results)
    completed = success + failed
    rate = (success / completed * 100.0) if completed else 0.0

    err_counts: dict[str, int] = {}
    for r in results:
        if r.get("ok") is False or r.get("status") == "failed":
            k = str(r.get("kind") or "unknown")
            err_counts[k] = err_counts.get(k, 0) + 1
    max_err = max(err_counts.values()) if err_counts else 1

    bars_html = ""
    if err_counts:
        for kind, cnt in sorted(err_counts.items(), key=lambda kv: -kv[1]):
            pct = max(4, int(round(cnt / max_err * 100)))
            bars_html += (
                f'<div class="bar-row"><span class="bar-lbl">{_esc(kind)}</span>'
                f'<div class="bar-track"><div class="bar-fill" style="width:{pct}%"></div></div>'
                f'<span class="bar-val">{cnt}</span></div>'
            )
    else:
        bars_html = '<p class="muted">No failures recorded.</p>'

    rows_html = ""
    for r in results:
        art_dir = r.get("artifact_dir")
        links: list[str] = []
        if art_dir:
            ad = Path(art_dir)
            for fname, lbl in (("failure.png", "Screenshot"), ("trace.zip", "Trace"), ("failure.html", "HTML")):
                lnk = _rel_link(out_path.parent, str(ad / fname), lbl)
                if lnk:
                    links.append(lnk)
        err_txt = redact(str(r.get("error") or ""))[:220]
        rows_html += (
            "<tr>"
            f'<td class="mono">{_esc(r.get("task") or "-")}</td>'
            f'<td>{_esc(r.get("email") or "-")}</td>'
            f'<td>{_badge(str(r.get("status") or ("ok" if r.get("ok") else "failed")))}</td>'
            f'<td>{_esc(r.get("proxy") or "-")}</td>'
            f'<td>{int(r.get("self_heals") or 0)}</td>'
            f'<td class="err">{_esc(err_txt)}</td>'
            f'<td class="links">{" · ".join(links) or "-"}</td>'
            "</tr>\n"
        )

    doc = f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8" />
<meta name="viewport" content="width=device-width,initial-scale=1" />
<title>Autoreg Report — {_esc(service)} ({_esc(run_id)})</title>
<style>
  :root {{ color-scheme: dark; }}
  body {{ margin:0; font-family:Inter,system-ui,-apple-system,Segoe UI,Roboto,sans-serif; background:#0b0f19; color:#e2e8f0; padding:28px; }}
  .wrap {{ max-width:1200px; margin:0 auto; }}
  h1 {{ margin:0 0 6px; font-size:24px; letter-spacing:-0.02em; }}
  .sub {{ color:#94a3b8; font-size:13px; margin-bottom:24px; }}
  .grid {{ display:grid; grid-template-columns:repeat(auto-fit,minmax(150px,1fr)); gap:12px; margin-bottom:24px; }}
  .card {{ background:#111827; border:1px solid #1f2937; border-radius:12px; padding:14px 16px; }}
  .card .lbl {{ color:#94a3b8; font-size:11px; text-transform:uppercase; letter-spacing:.06em; }}
  .card .val {{ font-size:26px; font-weight:700; margin-top:4px; }}
  .ok {{ color:#34d399; }} .warn {{ color:#fbbf24; }} .bad {{ color:#f87171; }} .acc {{ color:#38bdf8; }}
  .panel {{ background:#111827; border:1px solid #1f2937; border-radius:12px; padding:16px; margin-bottom:20px; }}
  .panel h2 {{ margin:0 0 12px; font-size:14px; color:#cbd5e1; text-transform:uppercase; letter-spacing:.05em; }}
  .bar-row {{ display:grid; grid-template-columns:130px 1fr 40px; gap:10px; align-items:center; margin:8px 0; font-size:13px; }}
  .bar-track {{ background:#1f2937; border-radius:999px; height:8px; overflow:hidden; }}
  .bar-fill {{ background:linear-gradient(90deg,#f87171,#fb923c); height:100%; }}
  .bar-val {{ text-align:right; font-variant-numeric:tabular-nums; color:#cbd5e1; }}
  table {{ width:100%; border-collapse:collapse; font-size:13px; }}
  th {{ text-align:left; color:#94a3b8; font-weight:600; border-bottom:1px solid #1f2937; padding:10px 8px; }}
  td {{ border-bottom:1px solid #1f293766; padding:10px 8px; vertical-align:top; }}
  .mono {{ font-family:ui-monospace,SFMono-Regular,Consolas,monospace; font-size:12px; }}
  .badge {{ display:inline-block; padding:2px 8px; border-radius:999px; border:1px solid; font-size:11px; font-weight:600; }}
  .err {{ color:#fca5a5; max-width:320px; word-break:break-word; }}
  .links a {{ color:#38bdf8; text-decoration:none; }} .links a:hover {{ text-decoration:underline; }}
  .muted {{ color:#64748b; font-size:13px; margin:0; }}
  footer {{ margin-top:20px; color:#64748b; font-size:12px; }}
</style>
</head>
<body>
<div class="wrap">
  <h1>Autoreg Batch Report</h1>
  <div class="sub">Service: <b>{_esc(service)}</b> · Run ID: <span class="mono">{_esc(run_id)}</span> · Generated: {_esc(now_iso())}</div>
  <div class="grid">
    <div class="card"><div class="lbl">Total</div><div class="val">{total}</div></div>
    <div class="card"><div class="lbl">Success</div><div class="val ok">{success}</div></div>
    <div class="card"><div class="lbl">Verified</div><div class="val ok">{verified}</div></div>
    <div class="card"><div class="lbl">Pending</div><div class="val warn">{pending}</div></div>
    <div class="card"><div class="lbl">Failed</div><div class="val bad">{failed}</div></div>
    <div class="card"><div class="lbl">Success Rate</div><div class="val acc">{rate:.1f}%</div></div>
    <div class="card"><div class="lbl">Self-Heals</div><div class="val acc">{heals}</div></div>
  </div>
  <div class="panel"><h2>Errors by Kind</h2>{bars_html}</div>
  <div class="panel"><h2>Tasks</h2>
    <table>
      <thead><tr><th>Task</th><th>Email</th><th>Status</th><th>Proxy</th><th>Heals</th><th>Error</th><th>Artifacts</th></tr></thead>
      <tbody>{rows_html or '<tr><td colspan="7" class="muted">No task records.</td></tr>'}</tbody>
    </table>
  </div>
  <footer>Autoreg v2.0.0 · Secrets redacted · All dynamic values HTML-escaped.</footer>
</div>
</body>
</html>
"""
    out_path.write_text(doc, encoding="utf-8")
    return out_path
