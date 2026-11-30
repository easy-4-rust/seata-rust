"""Inventory the full approved plan without turning declared checks into proof."""
from __future__ import annotations

import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parents[2]
SOURCES = (
    "docs/architecture/SEATA_RUST_ARCHITECTURE_PLAN.md",
    "docs/phase-0/v1-implementation-acceptance-checklist.md",
)
OUTPUT = "docs/full-plan-audit.json"


def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def inventory(path: str, raw: bytes) -> dict:
    """Retain every source line; classify blocks, never infer acceptance."""
    lines = raw.decode("utf-8-sig").splitlines()
    units = []
    sections: list[tuple[int, str]] = []
    pending: list[tuple[int, str]] = []
    fence = None

    def flush(kind="paragraph"):
        if not pending:
            return
        text = "\n".join(line for _, line in pending)
        checkbox = re.match(r"^\s*- \[([ xX])\] ", text)
        state = "not_revalidated"
        if checkbox:
            state = "declared_checked_not_revalidated" if checkbox[1].lower() == "x" else "declared_open"
            kind = "acceptance_item"
        units.append(dict(
            id=f"{path}:{pending[0][0]}", line_start=pending[0][0],
            line_end=pending[-1][0], sections=[title for _, title in sections],
            kind=kind, text=text, text_sha256=digest(text.encode()),
            assessment=state,
        ))
        pending.clear()

    for number, line in enumerate(lines, 1):
        marker = re.match(r"^\s*(`{3,}|~{3,})", line)
        if fence:
            pending.append((number, line))
            if marker and marker[1][0] == fence[0] and len(marker[1]) >= len(fence) and not line.strip()[len(marker[1]):].strip():
                flush("code_or_diagram")
                fence = None
            continue
        if marker:
            flush()
            pending.append((number, line))
            fence = marker[1]
            continue
        heading = re.match(r"^(#{1,6})\s+(.+?)\s*#*\s*$", line)
        if heading:
            flush()
            level = len(heading[1])
            while sections and sections[-1][0] >= level:
                sections.pop()
            sections.append((level, heading[2]))
            pending.append((number, line))
            flush("heading")
        elif not line.strip():
            flush()
        elif re.match(r"^\s*(?:[-*+] |\d+[.)] )", line):
            flush()
            pending.append((number, line))
            # Each list row is retained separately, including a repeated title.
            flush("list_item")
        elif line.lstrip().startswith("|"):
            flush()
            pending.append((number, line))
            flush("table_row")
        else:
            pending.append((number, line))
    if fence:
        raise ValueError(f"Unclosed code fence: {path}")
    flush()
    retained = {n for unit in units for n in range(unit["line_start"], unit["line_end"] + 1)}
    if any(n not in retained for n, line in enumerate(lines, 1) if line.strip()):
        raise ValueError(f"Source lines omitted: {path}")
    return dict(path=path, sha256=digest(raw), line_count=len(lines), units=units)


def build(root: Path = ROOT, sources=SOURCES) -> dict:
    documents = [inventory(path, (root / path).read_bytes()) for path in sources]
    counts = Counter(unit["assessment"] for document in documents for unit in document["units"])
    phases = []
    for phase in range(8):
        selected = [unit["id"] for unit in documents[0]["units"]
                    if unit["kind"] == "list_item" and any(
                        title.startswith(f"Phase {phase}：") for title in unit["sections"])]
        if not selected:
            raise ValueError(f"Missing Phase {phase} scope")
        phases.append(dict(phase=phase, items=selected, assessment="not_revalidated"))
    packages = []
    for package in range(8):
        prefix = f"WP-{package:02} —"
        selected = [unit["id"] for unit in documents[1]["units"]
                    if unit["kind"] == "acceptance_item" and any(
                        title.startswith(prefix) for title in unit["sections"])]
        if not selected:
            raise ValueError(f"Missing WP-{package:02} acceptance items")
        packages.append(dict(work_package=f"WP-{package:02}", items=selected,
                             assessment="not_revalidated"))
    return dict(schema=1, purpose="Full-source scope inventory; no runtime acceptance inferred",
                whole_plan_complete=False, verified_requirements=0,
                assessment_counts=dict(sorted(counts.items())), phases=phases,
                work_packages=packages, documents=documents)


def encoded(report: dict) -> bytes:
    return (json.dumps(report, ensure_ascii=False, indent=2) + "\n").encode("utf-8")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="Reject missing/stale inventory without writing")
    args = parser.parse_args()
    expected = encoded(build())
    output = ROOT / OUTPUT
    if args.check:
        if not output.is_file() or output.read_bytes() != expected:
            raise SystemExit("Full-plan inventory missing or stale; regenerate and review source changes")
    else:
        output.write_bytes(expected)
    report = json.loads(expected)
    print(json.dumps(dict(status="current", phases=len(report["phases"]),
                          work_packages=len(report["work_packages"]),
                          counts=report["assessment_counts"], whole_plan_complete=False)))


if __name__ == "__main__":
    main()
