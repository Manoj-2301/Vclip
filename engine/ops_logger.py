"""Non-intrusive automation for playbook.md, log.md, experiments.md, and learning.md."""

from __future__ import annotations

import csv
import datetime
import os
import re
import subprocess
from pathlib import Path
from typing import Any


def evaluate_playbook_gates(spec: dict[str, Any], base_dir: Path) -> list[str]:
    """Check playbook.md editorial/rights guidelines and return advisory notes (never blocks)."""
    notes: list[str] = []
    keep = spec.get("keep") or []
    teaser = spec.get("teaser") or {}
    total_dur = sum(max(0.0, float(b) - float(a)) for a, b in keep)
    if float(teaser.get("end", 0)) > float(teaser.get("start", 0)):
        total_dur += float(teaser["end"]) - float(teaser["start"])

    if total_dur < 12.0 or total_dur > 20.0:
        notes.append(f"duration={total_dur:.1f}s (playbook target 12-20s)")
    if not (spec.get("credit") or "").strip():
        notes.append("missing creator credit")
    proof_dir = base_dir / "proof"
    has_proof = proof_dir.is_dir() and any(p.name != ".gitkeep" for p in proof_dir.iterdir())
    if not has_proof:
        notes.append("no proof/ file attached yet")
    return notes


def _capture_proof_frame(render_path: Path, proof_path: Path) -> str:
    """Extract a single proof frame from rendered MP4 (best-effort)."""
    if not render_path.is_file():
        return "none"
    try:
        proof_path.parent.mkdir(parents=True, exist_ok=True)
        subprocess.run(
            [
                "ffmpeg", "-hide_banner", "-loglevel", "error", "-y",
                "-ss", "1.0", "-i", str(render_path),
                "-vframes", "1", "-q:v", "3", str(proof_path),
            ],
            check=True,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=15,
        )
        if proof_path.is_file():
            return f"proof/{proof_path.name}"
    except Exception:
        pass
    return "none"


def append_production_log(
    base_dir: Path,
    spec: dict[str, Any],
    out_name: str,
    *,
    source_url: str = "",
    published_url: str = "",
) -> None:
    """Append a structured clip entry to log.md without altering render behavior."""
    log_path = base_dir / "log.md"
    if not log_path.exists():
        log_path.write_text("# Production log\n\n", encoding="utf-8")

    render_path = base_dir / "renders" / out_name
    stem = Path(out_name).stem
    proof_frame = _capture_proof_frame(render_path, base_dir / "proof" / f"{stem}_frame.jpg")

    gate_notes = evaluate_playbook_gates(spec, base_dir)
    perm_note = "ok" if not any("proof/" in n for n in gate_notes) else "pending proof/"
    meta = spec.get("moment_meta") or {}
    layout = spec.get("layout", "split")
    score = meta.get("score", "-")
    hook = (spec.get("teaser_text") or "").strip() or "-"
    creator = (spec.get("credit") or "").strip() or "@creator"
    src = source_url or spec.get("src", "-")
    today = datetime.date.today().isoformat()
    edit_notes = f"layout={layout}, score={score}" + (f"; gates: {', '.join(gate_notes)}" if gate_notes else "")

    entry = (
        f"\n- **{today}** | `{out_name}` | creator: `{creator}` | source: `{src}` | "
        f"permission: `{perm_note}` | proof: `{proof_frame}` | hook: `{hook}` | "
        f"notes: {edit_notes} | reviewer: `pending` | approval: `pending` | "
        f"published: `{published_url or 'pending'}`\n"
    )
    with log_path.open("a", encoding="utf-8") as f:
        f.write(entry)


def sync_experiments_and_learning(base_dir: Path, row: dict[str, str]) -> None:
    """
    Sync scoreboard.csv metrics with experiments.md and auto-record completed
    experiment findings in learning.md.
    """
    exp_path = base_dir / "experiments.md"
    csv_path = base_dir / "data" / "scoreboard.csv"
    learn_path = base_dir / "learning.md"
    if not exp_path.is_file() or not csv_path.is_file():
        return

    with csv_path.open("r", encoding="utf-8", newline="") as f:
        rows = list(csv.DictReader(f))
    if not rows:
        return

    lines = exp_path.read_text(encoding="utf-8").splitlines()
    updated = False
    completed_findings: list[tuple[str, str, str, int, float]] = []

    for idx, line in enumerate(lines):
        if not line.startswith("|") or line.startswith("| ID") or line.startswith("|---"):
            continue
        cols = [c.strip() for c in line.strip("|").split("|")]
        if len(cols) < 7:
            continue
        exp_id, hypothesis, one_var, metric, sample_str, kill_cond, status = cols[:7]
        if status.lower() in ("winner", "killed", "done"):
            continue

        try:
            target_n = int(re.sub(r"[^\d]", "", sample_str) or "0")
        except ValueError:
            target_n = 0
        if target_n <= 0:
            continue

        matched = [
            r for r in rows
            if exp_id.lower() in " ".join(str(v) for v in r.values()).lower()
        ]
        if len(matched) < target_n:
            continue

        metric_key = metric.lower().strip()
        vals = []
        for r in matched[:target_n]:
            raw_v = r.get(metric_key) or r.get("views") or "0"
            try:
                vals.append(float(str(raw_v).replace(",", "").strip() or 0))
            except ValueError:
                vals.append(0.0)
        avg_val = sum(vals) / max(1, len(vals))

        new_status = "verified"
        if kill_cond and "<" in kill_cond:
            m = re.search(r"<\s*([\d.]+)", kill_cond)
            if m and avg_val < float(m.group(1)):
                new_status = "killed"

        cols[6] = new_status
        lines[idx] = "| " + " | ".join(cols[:7]) + " |"
        updated = True
        completed_findings.append((exp_id, hypothesis, metric, target_n, avg_val))

    if updated:
        exp_path.write_text("\n".join(lines) + "\n", encoding="utf-8")

    if completed_findings:
        if not learn_path.exists():
            learn_path.write_text("# Learning log\n\n", encoding="utf-8")
        existing_learn = learn_path.read_text(encoding="utf-8")
        today = datetime.date.today().isoformat()
        with learn_path.open("a", encoding="utf-8") as f:
            for exp_id, hypothesis, metric, n_samples, avg_val in completed_findings:
                if exp_id in existing_learn:
                    continue
                f.write(
                    f"\n- **{today}** | `{exp_id}` | question: {hypothesis} | "
                    f"finding: avg `{metric}` = `{avg_val:.1f}` across `n={n_samples}` | "
                    f"confidence: `verified`\n"
                )
