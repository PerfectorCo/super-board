#!/usr/bin/env python3
"""super-collect's `tasks` source: hand-written task files in ./tasks and their ledger.

    collect_tasks.py new   --brief <p> [--parent T-<id>] [--root .] [--yes]  # /super-task: task file + row
    collect_tasks.py list  [--root .] [--dir tasks]                         # candidates: new / changed / reopen
    collect_tasks.py sync  --board <snapshot.json> [--root .]               # proposed row updates from board
    collect_tasks.py write --results <r.json> [--board <snap.json>] [--root .] [--yes]

FEATURES.md (root) holds one row per task inside the super-collect:tasks marker block; text
outside the markers is the user's and is never touched. DECISIONS.md (root) is append-only.
This script never runs git, never touches GitHub, never edits a task file it did not create,
and writes nothing without --yes.

Exits: 0 ok · 2 broken FEATURES.md markers / bad brief / unknown parent · 64 bad args.
"""
from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterable

ID_RE = re.compile(r"^T-\d{4,}(-\d+)*$")
BEGIN = "<!-- super-collect:tasks:begin -->"
END = "<!-- super-collect:tasks:end -->"
HEADER = "| ID | Task | Status | Card | Parent | PR | Hash | Updated |"
SEP = "|---|---|---|---|---|---|---|---|"
UNGROUPED = "Ungrouped"
NONE = "—"


class LedgerError(Exception):
    """FEATURES.md has one marker without the other, or end before begin."""


@dataclass
class Row:
    id: str
    task: str
    status: str
    card: str
    parent: str
    pr: str
    hash: str
    updated: str
    feature: str


@dataclass
class Ledger:
    before: str
    rows: list[Row] = field(default_factory=list)
    bad: list[tuple[str, str]] = field(default_factory=list)
    after: str = ""


# ── IDs ──────────────────────────────────────────────────────────────────────

def id_key(task_id: str) -> tuple[int, ...]:
    return tuple(int(p) for p in task_id[2:].split("-"))


def next_top_id(ids: Iterable[str]) -> str:
    top = max((id_key(i)[0] for i in ids if ID_RE.match(i)), default=0)
    return f"T-{top + 1:04d}"


def next_child_id(parent: str, ids: Iterable[str]) -> str:
    prefix = parent + "-"
    ks = [int(i[len(prefix):]) for i in ids
          if i.startswith(prefix) and i[len(prefix):].isdigit()]
    return f"{parent}-{max(ks, default=0) + 1}"


# ── FEATURES.md block ───────────────────────────────────────────────────────

def _cells(line: str) -> list[str] | None:
    s = line.strip()
    if not (s.startswith("|") and s.endswith("|")) or len(s) < 2:
        return None
    parts = re.split(r"(?<!\\)\|", s[1:-1])
    return [p.strip().replace("\\|", "|") for p in parts]


def _esc(cell: str) -> str:
    return cell.replace("|", "\\|")


def parse_ledger(text: str) -> Ledger:
    b, e = text.find(BEGIN), text.find(END)
    if b < 0 and e < 0:
        return Ledger(text, [], [], "")
    if b < 0 or e < 0 or e < b:
        raise LedgerError("FEATURES.md: super-collect:tasks markers are broken")
    before, after = text[:b], text[e + len(END):]
    rows: list[Row] = []
    bad: list[tuple[str, str]] = []
    feature = UNGROUPED
    for line in text[b + len(BEGIN):e].splitlines():
        s = line.strip()
        if not s or s in (HEADER, SEP):
            continue
        if s.startswith("## "):
            feature = s[3:].strip() or UNGROUPED
            continue
        cells = _cells(s)
        if cells and len(cells) == 8 and ID_RE.match(cells[0]):
            rows.append(Row(*cells, feature=feature))
        else:
            bad.append((feature, line))
    return Ledger(before, rows, bad, after)


def _row_line(r: Row) -> str:
    cells = [r.id, r.task, r.status, r.card, r.parent, r.pr, r.hash, r.updated]
    return "| " + " | ".join(_esc(c) for c in cells) + " |"


def render_block(rows: list[Row], bad: list[tuple[str, str]]) -> str:
    groups = {r.feature for r in rows} | {f for f, _ in bad}
    order = sorted(groups - {UNGROUPED}) + ([UNGROUPED] if UNGROUPED in groups else [])
    parts = []
    for g in order:
        lines = [_row_line(r) for r in sorted((r for r in rows if r.feature == g), key=lambda r: id_key(r.id))]
        lines += [raw for f, raw in bad if f == g]
        parts.append(f"## {g}\n\n{HEADER}\n{SEP}\n" + "".join(l + "\n" for l in lines))
    return BEGIN + "\n" + "\n".join(parts) + END


def render_ledger(led: Ledger) -> str:
    return led.before + render_block(led.rows, led.bad) + led.after


# ── files ───────────────────────────────────────────────────────────────────

def file_hash(path: Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()[:8]


def front_matter(text: str) -> tuple[dict[str, str], str]:
    lines = text.splitlines(keepends=True)
    if not lines or lines[0].rstrip("\r\n") != "---":
        return {}, text
    for n, line in enumerate(lines[1:], start=1):
        if line.rstrip("\r\n") == "---":
            fm: dict[str, str] = {}
            for raw in lines[1:n]:
                s = re.sub(r"(^|\s)#.*$", "", raw).strip()
                if ":" in s:
                    k, v = s.split(":", 1)
                    if k.strip():
                        fm[k.strip()] = v.strip()
            return fm, "".join(lines[n + 1:])
    return {}, text


def slugify(text: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
    return s[:50].strip("-")


def append_decisions(root: Path, lines: list[str]) -> None:
    path = Path(root) / "DECISIONS.md"
    text = path.read_text() if path.exists() else "# Decisions\n\n"
    if text and not text.endswith("\n"):
        text += "\n"
    path.write_text(text + "".join(f"- {l}\n" for l in lines))


def main(argv: list[str] | None = None) -> int:
    import sys
    argv = sys.argv[1:] if argv is None else argv
    print(__doc__.strip().splitlines()[2], file=sys.stderr)
    return 64


if __name__ == "__main__":
    raise SystemExit(main())
