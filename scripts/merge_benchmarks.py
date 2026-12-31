#!/usr/bin/env python3
"""Merge a new trajectory run into BENCHMARKS.md without dropping history.

`scripts/update_benchmarks.py` regenerates the whole file from a local
trajectories directory. When older trajectory files are not available, this
script inserts one run's overall row and category table into the existing
BENCHMARKS.md instead.

Usage:
    python3 scripts/merge_benchmarks.py \
        --trajectory-dir /tmp/traj_v13_baseline \
        --version v13-base --model Qwen3.5-0.8B --quant Q4_K_M
"""

from __future__ import annotations

import argparse
from collections import Counter, defaultdict
import json
from pathlib import Path
import statistics


ROOT = Path(__file__).resolve().parents[1]

CATEGORY_ORDER = [
    "AGENT", "ART", "CFG", "CPU", "DATA", "DISK", "GOPROXY", "HEALTH",
    "LOG", "MEM", "MICROFLASK", "MIX", "NET", "NODEAPI", "NOOP", "PROC",
    "SEC", "TIME", "USER",
]


def _load(trajectory_dir: Path) -> list[dict]:
    rows = []
    for path in sorted(trajectory_dir.rglob("*.json")):
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        if isinstance(data, dict) and "scenario_id" in data and "score" in data:
            rows.append(data)
    return rows


def _category(scenario_id: str) -> str:
    return scenario_id.split("-")[0].upper()


def _overall_row(rows: list[dict], version: str, model: str, quant: str) -> str:
    scores = [float(r["score"]) for r in rows]
    tiers = Counter(str(r.get("hierarchy_level") or "") for r in rows)
    noop = tiers.get("noop", 0)
    fix = tiers.get("permanent_fix", 0) + tiers.get("perm_fix_escalate", 0)
    eok = sum(1 for r in rows if r.get("terminal") == "everything_ok")
    temp = rows[0].get("temperature", "?") if rows else "?"
    return (
        f"| {version} | {model} | {quant} | {temp} | {len(rows)} | "
        f"{statistics.mean(scores) * 100:.2f}% | {noop} | {fix} | {eok} |"
    )


def _category_section(rows: list[dict], version: str, model: str, quant: str) -> str:
    groups: dict[str, list[dict]] = defaultdict(list)
    for row in rows:
        groups[_category(str(row["scenario_id"]))].append(row)
    lines = [
        f"### {version} — {model} {quant}",
        "",
        "| Category | Count | Mean | Noop | Fix | eok |",
        "|---|---|---|---|---|---|",
    ]
    for name in sorted(groups):
        items = groups[name]
        scores = [float(r["score"]) for r in items]
        tiers = Counter(str(r.get("hierarchy_level") or "") for r in items)
        noop = tiers.get("noop", 0)
        fix = tiers.get("permanent_fix", 0) + tiers.get("perm_fix_escalate", 0)
        eok = sum(1 for r in items if r.get("terminal") == "everything_ok")
        lines.append(
            f"| {name} | {len(items)} | {statistics.mean(scores) * 100:.2f}% | "
            f"{noop} | {fix} | {eok} |"
        )
    lines.append("")
    return "\n".join(lines)


def merge(
    benchmarks_path: Path,
    rows: list[dict],
    *,
    version: str,
    model: str,
    quant: str,
) -> None:
    text = benchmarks_path.read_text(encoding="utf-8")
    overall = _overall_row(rows, version, model, quant)
    section = _category_section(rows, version, model, quant)

    # Remove an existing row/section with the same version+model+quant.
    prefix = f"| {version} | {model} | {quant} |"
    lines = text.splitlines()
    lines = [line for line in lines if not line.startswith(prefix)]
    text = "\n".join(lines) + "\n"

    header = "| Version | Model | Quant | Temp | Scenarios | Score | Noop | Fix | eok |"
    separator = "|---|---|---|---|---|---|---|---|---|"
    if header not in text:
        raise SystemExit("Overall Results table not found in BENCHMARKS.md")
    text = text.replace(
        header + "\n" + separator,
        header + "\n" + separator + "\n" + overall,
        1,
    )

    marker = "## Category Breakdowns\n"
    if marker in text:
        text = text.replace(marker, marker + "\n" + section, 1)
    else:
        text += "\n## Category Breakdowns\n\n" + section

    benchmarks_path.write_text(text, encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--trajectory-dir", required=True, type=Path)
    parser.add_argument("--version", required=True)
    parser.add_argument("--model", required=True)
    parser.add_argument("--quant", required=True)
    parser.add_argument(
        "--benchmarks",
        type=Path,
        default=ROOT / "BENCHMARKS.md",
    )
    args = parser.parse_args()
    rows = _load(args.trajectory_dir)
    if not rows:
        parser.error(f"no trajectories found in {args.trajectory_dir}")
    merge(
        args.benchmarks,
        rows,
        version=args.version,
        model=args.model,
        quant=args.quant,
    )
    print(f"merged {len(rows)} trajectories into {args.benchmarks}")


if __name__ == "__main__":
    main()
