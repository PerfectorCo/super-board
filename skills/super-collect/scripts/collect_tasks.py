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

import argparse
import hashlib
import json
import re
import sys
from dataclasses import dataclass, field
from datetime import date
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


# ── project helpers ─────────────────────────────────────────────────────────

IGNORED_NAMES = {"readme.md"}
FILE_ID_RE = re.compile(r"^(T-\d{4,}(?:-\d+)*)-")


def load_ledger(root: Path) -> Ledger:
    """FEATURES.md as a Ledger ready to render back; a missing file or block gets one."""
    path = Path(root) / "FEATURES.md"
    text = path.read_text() if path.exists() else ""
    led = parse_ledger(text)
    if BEGIN not in text:
        led.before = (text.rstrip("\n") + "\n\n") if text.strip() else "# Features\n\n"
        led.after = "\n"
    return led


def task_files(tasks_dir: Path) -> list[Path]:
    if not tasks_dir.is_dir():
        return []
    out = []
    for p in sorted(tasks_dir.rglob("*.md")):
        rel = p.relative_to(tasks_dir)
        if rel.parts[0] == "done" and len(rel.parts) > 1:
            continue
        if any(part.startswith((".", "_")) for part in rel.parts):
            continue
        if len(rel.parts) == 1 and p.name.lower() in IGNORED_NAMES:
            continue
        if p.is_file():
            out.append(p)
    return out


def file_id(path: Path) -> str | None:
    fm, _ = front_matter(path.read_text(errors="replace"))
    if ID_RE.match(fm.get("id", "")):
        return fm["id"]
    m = FILE_ID_RE.match(path.name)
    return m.group(1) if m else None


def known_ids(led: Ledger, tasks_dir: Path) -> set[str]:
    ids = {r.id for r in led.rows}
    for p in task_files(tasks_dir):
        fm, _ = front_matter(p.read_text(errors="replace"))
        for cand in (fm.get("id", ""), (FILE_ID_RE.match(p.name) or [None, ""])[1]):
            if cand and ID_RE.match(cand):
                ids.add(cand)
    return ids


def title_of(body: str, fallback: str) -> str:
    for line in body.splitlines():
        if line.startswith("# "):
            return line[2:].strip()
    return fallback


def emit(obj: dict) -> None:
    print(json.dumps(obj, ensure_ascii=False))


def fail(msg: str, rc: int = 2) -> int:
    emit({"status": "error", "error": msg})
    return rc


# ── new ─────────────────────────────────────────────────────────────────────

def cmd_new(args) -> int:
    root = Path(args.root)
    brief = Path(args.brief)
    try:
        text = brief.read_text()
    except (OSError, UnicodeDecodeError) as e:
        return fail(f"brief unreadable: {brief} ({e.__class__.__name__})")
    if not text.strip():
        return fail(f"brief is empty: {brief}")
    try:
        led = load_ledger(root)
    except LedgerError as e:
        return fail(str(e))
    by_id = {r.id: r for r in led.rows}
    parent = args.parent
    if parent is not None:
        if not ID_RE.match(parent):
            return fail(f"parent must look like T-0007 or T-0007-1: {parent}")
        if parent not in by_id:
            return fail(f"parent {parent} is not in FEATURES.md")
    tasks_dir = root / "tasks"
    ids = known_ids(led, tasks_dir)
    task_id = next_child_id(parent, ids) if parent else next_top_id(ids)

    fm, body = front_matter(text)
    feature = fm.get("feature") or (by_id[parent].feature if parent else "") or UNGROUPED
    slug = slugify(title_of(body, brief.stem)) or "task"
    folder = tasks_dir if feature == UNGROUPED else tasks_dir / (slugify(feature) or "ungrouped")
    target = folder / f"{task_id}-{slug}.md"
    rel = target.relative_to(root).as_posix()
    if target.exists():
        return fail(f"{rel} already exists")

    header = [("id", task_id)] + ([("parent", parent)] if parent else []) + [
        ("feature", feature), ("type", fm.get("type") or "feature"), ("priority", fm.get("priority") or "medium")]
    content = "---\n" + "".join(f"{k}: {v}\n" for k, v in header) + "---\n" + body
    out = {"status": "dry-run", "id": task_id, "path": rel, "feature": feature, "parent": parent}
    if not args.yes:
        emit(out)
        return 0

    folder.mkdir(parents=True, exist_ok=True)
    with open(target, "x") as fh:  # never overwrite
        fh.write(content)
    h = hashlib.sha256(content.encode()).hexdigest()[:8]
    led.rows.append(Row(task_id, rel, "New", NONE, parent or NONE, NONE, h, args.today, feature))
    (root / "FEATURES.md").write_text(render_ledger(led))
    append_decisions(root, [f"{args.today} · {task_id} created from {args.brief}"
                            + (f" · parent {parent}" if parent else "")])
    out["status"] = "ok"
    emit(out)
    return 0


# ── list ────────────────────────────────────────────────────────────────────

def settled(r: Row) -> bool:
    return r.card != NONE or r.status.startswith(("Dropped", "Duplicate"))


def _cell(v: str) -> str | None:
    return None if v in ("", NONE) else v


def root_of(r: Row, by_id: dict[str, Row]) -> Row:
    seen = set()
    while r.parent != NONE and r.parent in by_id and r.id not in seen:
        seen.add(r.id)
        r = by_id[r.parent]
    return r


def cmd_list(args) -> int:
    root = Path(args.root)
    tasks_dir = root / args.dir
    if not tasks_dir.is_dir():
        emit({"status": "empty"})
        return 0
    try:
        led = load_ledger(root)
    except LedgerError as e:
        return fail(str(e))
    by_id = {r.id: r for r in led.rows}
    ids = known_ids(led, tasks_dir)
    matched: set[str] = set()
    candidates, unchanged = [], 0

    for path in task_files(tasks_dir):
        rel = path.relative_to(root).as_posix()
        text = path.read_text(errors="replace")
        fm, body = front_matter(text)
        fid = fm.get("id") if ID_RE.match(fm.get("id", "")) else None
        base = by_id.get(fid) if fid else None
        paths = {rel} | ({base.task} if base else set())
        group = [r for r in led.rows if r.task in paths or r.id == fid]
        row = max(group, key=lambda r: id_key(r.id)) if group else None
        matched.update(r.id for r in group)
        h = file_hash(path)

        parent = fm.get("parent") if ID_RE.match(fm.get("parent", "")) else None
        card = None
        if row is None:
            task_id = fid or next_top_id(ids)
            ids.add(task_id)
            change = "new"
        else:
            task_id = row.id
            parent = parent or _cell(row.parent)
            card = _cell(row.card)
            if row.status == "Missing":
                change = "changed" if card else "new"
            elif row.status == "New":
                change = "new"
            elif h == row.hash and settled(row):
                unchanged += 1
                continue
            elif not card:
                change = "new"
            elif row.status.startswith(("Done", "Off board")):
                origin = root_of(row, by_id)
                task_id = next_child_id(origin.id, ids)
                ids.add(task_id)
                parent, card, change = origin.id, None, "reopen"
            else:
                change = "changed"

        sub = path.relative_to(tasks_dir).parts
        feature = (fm.get("feature") or (row.feature if row else "")
                   or (sub[0] if len(sub) > 1 else "") or UNGROUPED)
        parent_card = _cell(by_id[parent].card) if parent in by_id else None
        candidates.append({
            "id": task_id, "path": rel, "title": title_of(body, path.stem), "feature": feature,
            "type": fm.get("type") or "feature", "priority": fm.get("priority") or "medium",
            "parent": parent, "parent_card": parent_card, "fingerprint": f"task|{task_id}",
            "hash": h, "change": change, "card": card,
        })

    missing = [r.id for r in led.rows
               if r.id not in matched and r.status != "Missing" and not (root / r.task).exists()]
    emit({"status": "read", "candidates": candidates, "unchanged": unchanged, "missing": missing})
    return 0


# ── CLI ─────────────────────────────────────────────────────────────────────

class _Parser(argparse.ArgumentParser):
    def error(self, message):  # bad args exit 64, not argparse's 2
        self.print_usage(sys.stderr)
        print(f"{self.prog}: error: {message}", file=sys.stderr)
        raise SystemExit(64)


def build_parser() -> argparse.ArgumentParser:
    ap = _Parser(prog="collect_tasks.py", description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", parser_class=_Parser)
    sub.required = True
    today = date.today().isoformat()

    p = sub.add_parser("new", help="write a task file and a New row from a brief (/super-task)")
    p.add_argument("--brief", required=True)
    p.add_argument("--parent")
    p.add_argument("--root", default=".")
    p.add_argument("--yes", action="store_true")
    p.add_argument("--today", default=today, help=argparse.SUPPRESS)
    p.set_defaults(func=cmd_new)

    p = sub.add_parser("list", help="candidates: new / changed / reopen task files, and missing rows")
    p.add_argument("--root", default=".")
    p.add_argument("--dir", default="tasks")
    p.set_defaults(func=cmd_list)
    return ap


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
