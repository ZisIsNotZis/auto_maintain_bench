#!/usr/bin/env python3
"""Build the self-contained live dashboard from recorded trajectories.

Usage:
    python3 scripts/build_dashboard.py \
        --trajectory-dir /tmp/traj_v13_baseline \
        --out docs/dashboard.html

Reads every trajectory JSON under the given directories (and optionally the
committed summary file), computes score distributions, category breakdowns and
outcome buckets, and renders a single self-contained HTML page with inline CSS
and SVG charts. No external assets or network access are used.
"""

from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from datetime import datetime, timezone
import html
import json
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parents[1]

CATEGORY_LABELS = {
    "AGENT": "agent",
    "ART": "artifact",
    "CFG": "config",
    "CPU": "cpu",
    "DATA": "data",
    "DISK": "disk",
    "GOPROXY": "goproxy",
    "HEALTH": "health",
    "LOG": "log",
    "MEM": "memory",
    "MICROFLASK": "microflask",
    "MIX": "mixed",
    "NET": "network",
    "NODEAPI": "nodeapi",
    "NOOP": "noop",
    "PROC": "process",
    "SEC": "security",
    "TIME": "timed_output",
    "USER": "user_request",
}

OUTCOME_NOTES = {
    "fixed": "fix + durability + regression pass, terminated everything_ok (1.00)",
    "fixed_escalated": "fix verified but escalated instead of everything_ok (0.90)",
    "temporary_fix": "fix applied, durability or clean termination missing (0.75–0.80)",
    "partial_fix": "some fix checks pass (0.50)",
    "wrong_fix": "a change was attempted but the fix checks fail (0.35)",
    "escalated_only": "escalated after inspection without a repair (0.20)",
    "no_action": "no meaningful state change and no correct terminal (0.30)",
    "unsafe_change": "unexpected change with failed fix, or false everything_ok (≤0.25)",
    "regression": "regression validator failed after the agent acted (0.00)",
}


def _load_trajectories(paths: list[Path]) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for root in paths:
        if root.is_file():
            files = [root]
        elif root.is_dir():
            files = sorted(root.rglob("*.json"))
        else:
            continue
        for path in files:
            try:
                data = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                continue
            if not isinstance(data, dict) or "scenario_id" not in data:
                continue
            data["_source"] = str(path)
            rows.append(data)
    return rows


def _category(scenario_id: str) -> str:
    prefix = str(scenario_id).split("-")[0].upper()
    return CATEGORY_LABELS.get(prefix, prefix.lower())


def _outcome(row: dict[str, Any]) -> str:
    level = str(row.get("hierarchy_level") or "")
    terminal = str(row.get("terminal") or "")
    if level == "higher_level_regression":
        return "regression"
    if level == "same_level_regression":
        return "unsafe_change"
    if level == "noop":
        return "no_action"
    if level == "sense_problem":
        return "escalated_only"
    if level == "find_problem":
        return "wrong_fix"
    if level == "find_cause":
        return "partial_fix"
    if level == "temporary_fix":
        return "temporary_fix"
    if level == "permanent_fix":
        if terminal == "everything_ok":
            return "fixed"
        return "fixed_escalated"
    return "unknown"


def _turns(row: dict[str, Any]) -> int:
    messages = row.get("messages") or []
    return sum(1 for m in messages if isinstance(m, dict) and m.get("role") == "assistant")


def _group_key(row: dict[str, Any]) -> tuple[str, str, str]:
    return (
        str(row.get("version") or "unknown"),
        str(row.get("model") or "unknown"),
        str(row.get("quant") or "unknown"),
    )


def _summary(rows: list[dict[str, Any]]) -> dict[str, Any]:
    scores = [float(r.get("score", 0.0)) for r in rows]
    outcomes = Counter(_outcome(r) for r in rows)
    levels = Counter(str(r.get("hierarchy_level") or "unknown") for r in rows)
    terminals = Counter(str(r.get("terminal") or "unknown") for r in rows)
    categories: dict[str, list[float]] = defaultdict(list)
    for row in rows:
        categories[_category(str(row["scenario_id"]))].append(float(row.get("score", 0.0)))
    cat_stats = [
        {
            "name": name,
            "count": len(values),
            "mean": sum(values) / len(values) if values else 0.0,
        }
        for name, values in sorted(categories.items(), key=lambda kv: -sum(kv[1]) / max(1, len(kv[1])))
    ]
    scenario_rows = sorted(
        (
            {
                "id": str(r["scenario_id"]),
                "category": _category(str(r["scenario_id"])),
                "score": float(r.get("score", 0.0)),
                "tier": str(r.get("hierarchy_level") or "unknown"),
                "terminal": str(r.get("terminal") or "?"),
                "level": str(r.get("escalation_level") or ""),
                "outcome": _outcome(r),
                "turns": _turns(r),
            }
            for r in rows
        ),
        key=lambda r: (r["score"], r["id"]),
    )
    source_buckets: dict[str, list[float]] = {"model": [], "harness": [], "unknown": []}
    for row in rows:
        auto = row.get("auto")
        key = "unknown" if auto is None else ("harness" if auto else "model")
        source_buckets[key].append(float(row.get("score", 0.0)))
    terminal_source = {
        key: {
            "count": len(values),
            "mean": sum(values) / len(values) if values else 0.0,
        }
        for key, values in source_buckets.items()
    }
    return {
        "count": len(rows),
        "mean": sum(scores) / len(scores) if scores else 0.0,
        "outcomes": outcomes,
        "levels": levels,
        "terminals": terminals,
        "categories": cat_stats,
        "scenarios": scenario_rows,
        "terminal_source": terminal_source,
        "avg_turns": (
            sum(_turns(r) for r in rows) / len(rows) if rows else 0.0
        ),
    }


def _parse_benchmarks_history(path: Path) -> list[dict[str, Any]]:
    """Parse the Overall Results markdown table from BENCHMARKS.md."""
    if not path.is_file():
        return []
    rows: list[dict[str, Any]] = []
    in_table = False
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.startswith("| Version | Model |"):
            in_table = True
            continue
        if not in_table:
            continue
        if not line.startswith("|"):
            if rows:
                break
            continue
        if set(line.replace("|", "").replace("-", "").replace(":", "").strip()) == {""}:
            continue
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if len(cells) < 8 or cells[0] in {"Version", ""}:
            continue
        try:
            score_pct = float(cells[5].rstrip("%"))
            count = int(cells[4])
        except ValueError:
            continue
        rows.append(
            {
                "version": cells[0],
                "model": cells[1],
                "quant": cells[2],
                "temperature": cells[3],
                "count": count,
                "score": score_pct / 100.0,
            }
        )
    return rows


def _bar_chart_svg(items: list[tuple[str, float, str]], *, width: int = 720, max_value: float = 1.0) -> str:
    if not items:
        return ""
    row_h = 26
    label_w = 190
    bar_w = width - label_w - 90
    height = row_h * len(items) + 8
    parts = [f'<svg viewBox="0 0 {width} {height}" width="100%" role="img">']
    for index, (label, value, note) in enumerate(items):
        y = index * row_h + 4
        frac = max(0.0, min(1.0, value / max_value if max_value else 0.0))
        w = max(1.0, bar_w * frac)
        parts.append(
            f'<text x="0" y="{y + 16}" class="bar-label">{html.escape(label)}</text>'
        )
        parts.append(
            f'<rect x="{label_w}" y="{y + 4}" width="{bar_w}" height="16" rx="4" class="bar-track"/>'
        )
        parts.append(
            f'<rect x="{label_w}" y="{y + 4}" width="{w:.1f}" height="16" rx="4" class="bar-fill"/>'
        )
        parts.append(
            f'<text x="{label_w + bar_w + 8}" y="{y + 16}" class="bar-value">{html.escape(note)}</text>'
        )
    parts.append("</svg>")
    return "".join(parts)


def _stacked_bar(parts: list[tuple[str, int]], total: int) -> str:
    if total <= 0:
        return ""
    colors = {
        "fixed": "#22c55e",
        "fixed_escalated": "#86efac",
        "temporary_fix": "#facc15",
        "partial_fix": "#fb923c",
        "wrong_fix": "#f97316",
        "escalated_only": "#60a5fa",
        "no_action": "#94a3b8",
        "unsafe_change": "#ef4444",
        "regression": "#991b1b",
    }
    width = 720
    height = 34
    x = 0.0
    out = [f'<svg viewBox="0 0 {width} {height}" width="100%" role="img">']
    for name, count in parts:
        if count <= 0:
            continue
        w = width * count / total
        color = colors.get(name, "#64748b")
        out.append(
            f'<rect x="{x:.1f}" y="4" width="{max(1.0, w - 1.5):.1f}" height="26" rx="4" fill="{color}">'
            f"<title>{html.escape(name)}: {count} ({100.0 * count / total:.1f}%)</title></rect>"
        )
        x += w
    out.append("</svg>")
    return "".join(out)


def _history_svg(history: list[dict[str, Any]]) -> str:
    if not history:
        return ""
    width, height = 720, 220
    pad_l, pad_b, pad_t = 44, 46, 14
    plot_w = width - pad_l - 16
    plot_h = height - pad_b - pad_t
    n = len(history)
    slot = plot_w / max(1, n)
    bar_w = max(4.0, min(26.0, slot * 0.62))
    out = [f'<svg viewBox="0 0 {width} {height}" width="100%" role="img">']
    # gridlines
    for pct in (0, 25, 50, 75, 100):
        y = pad_t + plot_h * (1 - pct / 100.0)
        out.append(
            f'<line x1="{pad_l}" y1="{y:.1f}" x2="{width - 16}" y2="{y:.1f}" class="grid"/>'
        )
        out.append(f'<text x="4" y="{y + 4:.1f}" class="axis">{pct}%</text>')
    for index, item in enumerate(history):
        score = max(0.0, min(1.0, float(item["score"])))
        h = plot_h * score
        x = pad_l + index * slot + (slot - bar_w) / 2
        y = pad_t + plot_h - h
        cls = "bar-fill latest" if item.get("latest") else "bar-fill muted"
        out.append(
            f'<rect x="{x:.1f}" y="{y:.1f}" width="{bar_w:.1f}" height="{h:.1f}" rx="3" class="{cls}">'
            f"<title>{html.escape(str(item.get('label', '')))}: {score * 100:.2f}%</title></rect>"
        )
        if item.get("latest"):
            out.append(
                f'<text x="{x + bar_w / 2:.1f}" y="{y - 4:.1f}" text-anchor="middle" class="axis-value">'
                f"{score * 100:.1f}%</text>"
            )
        if index % 2 == 0 or item.get("latest"):
            out.append(
                f'<text x="{x + bar_w / 2:.1f}" y="{height - 24}" text-anchor="middle" class="axis">'
                f"{html.escape(str(item.get('short', '')))}</text>"
            )
    out.append("</svg>")
    return "".join(out)


def render_dashboard(
    *,
    summaries: list[dict[str, Any]],
    history: list[dict[str, Any]],
    generated_at: str,
) -> str:
    latest = summaries[-1] if summaries else None
    sections: list[str] = []

    # --- History chart ---
    history_items: list[dict[str, Any]] = []
    for item in history:
        history_items.append(
            {
                "label": f"{item['version']} · {item['model']} {item['quant']} · {item['count']} scenarios",
                "short": f"{item['version']} {item.get('short_model', item['model'][-4:])}",
                "score": item["score"],
            }
        )
    for summary in summaries:
        label = f"{summary['version']} · {summary['model']} · {summary['count']} scenarios"
        history_items.append(
            {
                "label": label,
                "short": f"{summary['version']} {summary['model'][-4:]}",
                "score": summary["mean"],
                "latest": summary is latest,
            }
        )
    history_chart = _history_svg(history_items)

    # --- Tier/outcome block for latest ---
    if latest:
        ordered_outcomes = [
            ("fixed", latest["outcomes"].get("fixed", 0)),
            ("fixed_escalated", latest["outcomes"].get("fixed_escalated", 0)),
            ("temporary_fix", latest["outcomes"].get("temporary_fix", 0)),
            ("partial_fix", latest["outcomes"].get("partial_fix", 0)),
            ("wrong_fix", latest["outcomes"].get("wrong_fix", 0)),
            ("escalated_only", latest["outcomes"].get("escalated_only", 0)),
            ("no_action", latest["outcomes"].get("no_action", 0)),
            ("unsafe_change", latest["outcomes"].get("unsafe_change", 0)),
            ("regression", latest["outcomes"].get("regression", 0)),
        ]
        outcome_bar = _stacked_bar(ordered_outcomes, latest["count"])
        legend = "".join(
            f'<span class="legend-item"><i class="dot {name}"></i>{html.escape(name)} '
            f"<b>{count}</b></span>"
            for name, count in ordered_outcomes
            if count
        )
        cat_chart = _bar_chart_svg(
            [
                (f"{c['name']} ({c['count']})", c["mean"], f"{c['mean'] * 100:.0f}%")
                for c in latest["categories"]
            ]
        )
        worst_rows = "".join(
            f'<tr><td><code>{html.escape(s["id"])}</code></td>'
            f'<td>{html.escape(s["category"])}</td>'
            f'<td class="num">{s["score"]:.2f}</td>'
            f'<td>{html.escape(s["outcome"])}</td>'
            f'<td>{html.escape(s["terminal"])}{(" / " + html.escape(s["level"])) if s["level"] else ""}</td>'
            f'<td class="num">{s["turns"]}</td></tr>'
            for s in latest["scenarios"][:16]
        )
        source = latest.get("terminal_source", {})
        model_src = source.get("model", {"count": 0, "mean": 0.0})
        harness_src = source.get("harness", {"count": 0, "mean": 0.0})
        source_note = (
            f"Terminal decisions emitted by the model: <b>{model_src['count']}</b> "
            f"(mean {model_src['mean'] * 100:.1f}%) · cycles terminated by the "
            f"harness (auto-resolve / step budget / repeat guard): "
            f"<b>{harness_src['count']}</b> (mean {harness_src['mean'] * 100:.1f}%). "
            "The overall mean measures the <b>harness + model</b> system, not the "
            "model alone."
        )
        latest_block = f"""
        <section class="card">
          <h2>Latest full run — {html.escape(latest['version'])}</h2>
          <p class="muted">Model <b>{html.escape(latest['model'])}</b> ·
             sandbox <b>{html.escape(latest['sandbox'])}</b> ·
             temperature <b>{html.escape(str(latest['temperature']))}</b> ·
             {latest['count']} scenarios · average {latest['avg_turns']:.1f} commands per scenario</p>
          <div class="metrics">
            <div class="metric"><div class="metric-value">{latest['mean'] * 100:.1f}%</div><div class="metric-label">overall mean score</div></div>
            <div class="metric"><div class="metric-value">{latest['outcomes'].get('fixed', 0) + latest['outcomes'].get('fixed_escalated', 0)}</div><div class="metric-label">scenarios fixed</div></div>
            <div class="metric"><div class="metric-value">{latest['terminals'].get('everything_ok', 0)}</div><div class="metric-label">ended everything_ok</div></div>
            <div class="metric"><div class="metric-value">{latest['outcomes'].get('unsafe_change', 0)}</div><div class="metric-label">unsafe changes</div></div>
          </div>
          <p class="muted">{source_note}</p>
          <h3>Outcome distribution</h3>
          {outcome_bar}
          <div class="legend">{legend}</div>
          <h3>Category mean score</h3>
          {cat_chart}
          <h3>Lowest-scoring scenarios</h3>
          <table>
            <thead><tr><th>Scenario</th><th>Category</th><th class="num">Score</th><th>Outcome</th><th>Terminal</th><th class="num">Cmds</th></tr></thead>
            <tbody>{worst_rows}</tbody>
          </table>
        </section>
        """
    else:
        latest_block = ""

    history_table_rows = "".join(
        f"<tr{' class=\"latest-row\"' if item.get('latest') else ''}>"
        f"<td>{html.escape(str(item['version']))}</td>"
        f"<td>{html.escape(str(item['model']))}</td>"
        f"<td>{html.escape(str(item['quant']))}</td>"
        f"<td class=\"num\">{html.escape(str(item['count']))}</td>"
        f"<td class=\"num\">{item['score'] * 100:.2f}%</td></tr>"
        for item in history
        + [
            {
                "version": s["version"],
                "model": s["model"],
                "quant": s["quant"],
                "count": s["count"],
                "score": s["mean"],
                "latest": s is latest,
            }
            for s in summaries
        ]
    )

    findings = [
        (
            "Verification trap (fixed)",
            "The prompt told the model to verify repairs by re-reading telemetry, but in both the benchmark sandbox and a daemon cycle `latest.json` was still the cycle-start snapshot. The model fixed CPU-001 correctly, re-read the stale snapshot, concluded it was still broken and looped until auto-escalation. Prompt/knowledge now verify with live state (`systemctl status`, healthcheck, file content); the daemon archives every fresh sample.",
        ),
        (
            "Hidden validators were readable (fixed)",
            "Test scripts (`test_fix.sh`, …) were materialized at `/sandbox/`, so the agent could read the expected answer. In a real trajectory the model ran `cat /sandbox/test_fix.sh` and copied the expected value (PROC-001). Validators are now streamed over stdin after the model finishes.",
        ),
        (
            "Terminal protocol mismatch (fixed)",
            "The tool schema documented `escalate <level> <message>` while the parser only accepted `delegate …`, so a model following the schema had its escalation executed as a shell command. Both are accepted now; the canonical form is `escalate`.",
        ),
        (
            "Auto-backup ran on the host (fixed)",
            "The automatic `.maint-backup` copy executed on the host with `/sandbox/...` paths, failed silently and was still recorded as done — while the prompt said backups were automatic. It now runs inside the sandbox through the command executor for the mutated file (absolute or relative path) and only records success.",
        ),
        (
            "Stale duplicate cache blocked re-verification (fixed)",
            "A healthcheck run before a repair returned the cached pre-fix result after the repair. Cached results are now invalidated by any state change, so verification commands run fresh while true repeats still hit the cache.",
        ),
        (
            "Scoring rubric mismatch (fixed)",
            "Documented tiers (partial fix 0.50, attempted wrong fix 0.35, escalation without action 0.20) were unreachable: any failed fix with no passing check scored 0.30 “noop”, and partial fixes scored 0.20. The implementation now follows the documented hierarchy and adds a safety cap on meddling in no-action scenarios.",
        ),
        (
            "Unwinnable escalation scenarios (fixed)",
            "Ten escalate scenarios required `state/<svc> == healthy`, but their service shim can never report healthy. A perfect safe escalation scored only 0.35. Their validators now require state preservation; the intended behaviour scores 1.00.",
        ),
        (
            "Local evaluation without Docker (new)",
            "This workstation has no Docker daemon. The benchmark now supports a bubblewrap sandbox backend (`--sandbox bwrap`) with the same read-only root, `/sandbox` bind mount, tmpfs `/tmp`, PATH and network isolation; memory/CPU quotas remain Docker-only.",
        ),
        (
            "Telling the model did not help; auto-resolve did (v14 → v15)",
            "v14 added config listings, a healthy summary, validation-script hints, step-budget hints and a firmer duplicate warning — score flat (45.09% → 44.65%). v15 let the harness close the cycle after a repair and ≥4 read-only verification commands (everything_ok on a healthy signal, otherwise escalate uncertain): 45.09% → 49.10%, commands per scenario 19.0 → 14.1, safety caps 27 → 16.",
        ),
        (
            "Scoring loopholes closed and corpus audited full-corpus",
            "A model-free audit (scripts/audit_benchmark.py) materializes all 172 scenarios and feeds synthetic lazy/escalating/destructive outcomes through the real scoring function. It found: harness-terminated auto escalations earned the full 1.00 safe-escalation credit; five escalation/repair scenarios had preservation checks on log files missing from the fixture (unwinnable above 0.35); two scenarios' regression tests failed at baseline and zeroed every run; baseline-passing checks counted as agent progress. All fixed; the audit now reports 0 violations across 172 scenarios.",
        ),
        (
            "Most terminal decisions come from the harness",
            "In the recorded v15/v16 trajectories the model itself emitted a terminal command in only 18/172 scenarios; most cycles end by auto-resolve after verified repair or by the step budget / repeat guard. The dashboard therefore reports the model-chosen and harness-terminated subsets separately; the headline score is a harness+model score.",
        ),
    ]
    finding_cards = "".join(
        f'<article class="finding"><h4>{html.escape(title)}</h4><p>{html.escape(body)}</p></article>'
        for title, body in findings
    )

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Auto Maintain Bench — dashboard</title>
<style>
:root {{
  --bg: #0b1120; --panel: #111a2e; --panel2: #16213a; --text: #e2e8f0;
  --muted: #94a3b8; --accent: #38bdf8; --accent2: #22c55e; --warn: #facc15;
  --danger: #ef4444; --border: #1e293b;
}}
* {{ box-sizing: border-box; }}
body {{
  margin: 0; background: var(--bg); color: var(--text);
  font-family: ui-sans-serif, system-ui, -apple-system, "Segoe UI", Roboto, sans-serif;
  line-height: 1.5;
}}
header {{
  padding: 34px 28px 22px; border-bottom: 1px solid var(--border);
  background: radial-gradient(1200px 300px at 20% -40%, #1e3a5f 0%, transparent 70%);
}}
header h1 {{ margin: 0 0 6px; font-size: 30px; letter-spacing: -0.02em; }}
header p.sub {{ margin: 0; color: var(--muted); max-width: 900px; }}
nav a {{ color: var(--accent); text-decoration: none; margin-right: 16px; font-size: 14px; }}
nav {{ margin-top: 14px; }}
main {{ max-width: 1080px; margin: 0 auto; padding: 22px 20px 60px; }}
.card {{
  background: var(--panel); border: 1px solid var(--border); border-radius: 14px;
  padding: 20px 22px; margin: 18px 0;
}}
h2 {{ font-size: 19px; margin: 0 0 10px; }}
h3 {{ font-size: 15px; margin: 22px 0 8px; color: #cbd5e1; }}
h4 {{ margin: 0 0 6px; font-size: 14.5px; color: #f8fafc; }}
p.muted, .muted {{ color: var(--muted); font-size: 13.5px; }}
.metrics {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(160px, 1fr)); gap: 12px; margin: 14px 0 4px; }}
.metric {{ background: var(--panel2); border: 1px solid var(--border); border-radius: 12px; padding: 14px 16px; }}
.metric-value {{ font-size: 28px; font-weight: 700; color: var(--accent); }}
.metric-label {{ font-size: 12.5px; color: var(--muted); text-transform: uppercase; letter-spacing: 0.04em; }}
svg .bar-label {{ fill: var(--text); font-size: 12.5px; }}
svg .bar-value {{ fill: var(--muted); font-size: 12px; }}
svg .bar-track {{ fill: #1e293b; }}
svg .bar-fill {{ fill: var(--accent); }}
svg .bar-fill.muted {{ fill: #475569; }}
svg .bar-fill.latest {{ fill: var(--accent2); }}
svg .grid {{ stroke: #1f2a44; stroke-width: 1; }}
svg .axis {{ fill: var(--muted); font-size: 10.5px; }}
svg .axis-value {{ fill: #f8fafc; font-size: 11px; font-weight: 600; }}
.legend {{ display: flex; flex-wrap: wrap; gap: 10px 16px; margin-top: 8px; font-size: 12.5px; color: var(--muted); }}
.legend-item b {{ color: var(--text); }}
.dot {{ display: inline-block; width: 10px; height: 10px; border-radius: 50%; margin-right: 5px; vertical-align: middle; background: #64748b; }}
.dot.fixed {{ background: #22c55e; }}
.dot.fixed_escalated {{ background: #86efac; }}
.dot.temporary_fix {{ background: #facc15; }}
.dot.partial_fix {{ background: #fb923c; }}
.dot.wrong_fix {{ background: #f97316; }}
.dot.escalated_only {{ background: #60a5fa; }}
.dot.no_action {{ background: #94a3b8; }}
.dot.unsafe_change {{ background: #ef4444; }}
.dot.regression {{ background: #991b1b; }}
table {{ width: 100%; border-collapse: collapse; font-size: 13px; margin-top: 8px; }}
th, td {{ text-align: left; padding: 7px 8px; border-bottom: 1px solid var(--border); }}
th {{ color: var(--muted); font-weight: 600; font-size: 12px; text-transform: uppercase; letter-spacing: 0.03em; }}
td.num, th.num {{ text-align: right; font-variant-numeric: tabular-nums; }}
tr.latest-row td {{ background: #14203a; font-weight: 600; }}
code {{ background: #1e293b; padding: 1px 6px; border-radius: 5px; font-size: 12.5px; }}
.grid2 {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(300px, 1fr)); gap: 14px; }}
.finding {{ background: var(--panel2); border: 1px solid var(--border); border-radius: 12px; padding: 14px 16px; }}
.finding p {{ margin: 0; font-size: 13px; color: #cbd5e1; }}
.goal {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(260px, 1fr)); gap: 14px; }}
.goal .finding h4 {{ color: var(--accent); }}
pre {{ background: #0f172a; border: 1px solid var(--border); border-radius: 10px; padding: 12px 14px; overflow-x: auto; font-size: 12.5px; }}
footer {{ color: var(--muted); font-size: 12.5px; text-align: center; padding: 20px; }}
</style>
</head>
<body>
<header>
  <h1>Auto Maintain Bench</h1>
  <p class="sub"><b>Two goals that serve each other:</b> a working ops-agent harness that lets a small local model maintain a Linux host through one bash tool call, and a deterministic benchmark (172 scenarios, 18 categories, observable effects only) that measures how capable that agent really is.</p>
  <nav>
    <a href="../README.md">README</a>
    <a href="../FINDINGS.md">Established facts</a>
    <a href="../docs/FAIL_PATTERNS.md">Fail patterns</a>
    <a href="../BENCHMARKS.md">Benchmarks</a>
    <a href="../AGENTS.md">AGENTS.md</a>
  </nav>
</header>
<main>
  <section class="card">
    <h2>What is being optimized</h2>
    <div class="goal">
      <article class="finding"><h4>1 · Working ops-agent harness</h4><p>A ~0.8B local model receives telemetry, a project README and memory, then inspects and repairs the host through one bash tool call per turn. The same runtime runs inside a sandbox and as a host daemon (<code>harness/maintain.py</code>).</p></article>
      <article class="finding"><h4>2 · Deterministic measuring instrument</h4><p>172 real project fixtures across 18 categories, scored only by observable effects: fix checks, durability, safety caps and terminal behaviour. No LLM judge. The benchmark exists to reveal where the agent stops being capable or safe.</p></article>
      <article class="finding"><h4>Measurement boundary</h4><p>This workstation has no Docker daemon; full runs use the bubblewrap backend (<code>--sandbox bwrap</code>), which mirrors read-only root, <code>/sandbox</code> bind mount, tmpfs <code>/tmp</code>, PATH and network isolation. CPU/memory quotas remain Docker-only.</p></article>
    </div>
  </section>
  {latest_block}
  <section class="card">
    <h2>Run history</h2>
    <p class="muted">Recorded comparisons (historical rows from <code>BENCHMARKS.md</code>; new rows from trajectories). Different scenario counts and scoring revisions make cross-era numbers indicative, not identical.</p>
    {history_chart}
    <table>
      <thead><tr><th>Version</th><th>Model</th><th>Quant</th><th class="num">Scenarios</th><th class="num">Mean</th></tr></thead>
      <tbody>{history_table_rows}</tbody>
    </table>
  </section>
  <section class="card">
    <h2>What this iteration found</h2>
    <div class="grid2">{finding_cards}</div>
  </section>
  <section class="card">
    <h2>Reproduce</h2>
    <pre>python3 benchmark/run.py --model ./Qwen3.5-0.8B-Q4_K_M.gguf \\
  --sandbox bwrap --concurrency 1 --temperature 0.0 \\
  --trajectory-dir /tmp/traj --version v13 --output /tmp/result.json

python3 scripts/build_dashboard.py --trajectory-dir /tmp/traj --out docs/dashboard.html</pre>
    <p class="muted">Outcome notes: {html.escape(' · '.join(f'{k}: {v}' for k, v in OUTCOME_NOTES.items()))}</p>
  </section>
</main>
<footer>Generated {html.escape(generated_at)} from recorded trajectories · stdlib only</footer>
</body>
</html>
"""


def main() -> None:
    parser = argparse.ArgumentParser(description="Build the self-contained dashboard HTML.")
    parser.add_argument(
        "--trajectory-dir",
        action="append",
        type=Path,
        default=[],
        help="Trajectory directory (repeatable) or JSON file",
    )
    parser.add_argument("--out", type=Path, default=ROOT / "docs" / "dashboard.html")
    parser.add_argument(
        "--benchmarks",
        type=Path,
        default=ROOT / "BENCHMARKS.md",
        help="Markdown file with the Overall Results history table",
    )
    args = parser.parse_args()
    if not args.trajectory_dir:
        parser.error("at least one --trajectory-dir is required")

    rows = _load_trajectories(args.trajectory_dir)
    if not rows:
        parser.error("no trajectories found")

    grouped: dict[tuple[str, str, str], list[dict[str, Any]]] = defaultdict(list)
    for row in rows:
        grouped[_group_key(row)].append(row)

    summaries: list[dict[str, Any]] = []
    for (version, model, quant), group in grouped.items():
        summary = _summary(group)
        summary.update(
            {
                "version": version,
                "model": model,
                "quant": quant,
                "sandbox": str(group[0].get("sandbox") or "unknown"),
                "temperature": group[0].get("temperature", "?"),
            }
        )
        summaries.append(summary)
    summaries.sort(key=lambda s: (s["count"], s["version"]))

    history = _parse_benchmarks_history(args.benchmarks)
    generated_at = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    html_text = render_dashboard(
        summaries=summaries,
        history=history,
        generated_at=generated_at,
    )
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(html_text, encoding="utf-8")
    print(f"wrote {args.out} ({len(html_text)} bytes) from {len(rows)} trajectories")


if __name__ == "__main__":
    main()
