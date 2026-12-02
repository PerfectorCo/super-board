---
name: super-task
description: Turn a brief file into a task file in ./tasks with an auto-generated ID (T-0001, or a child T-0007-1 under a parent task) and a New row in FEATURES.md, ready for /super-collect tasks to file onto the board. Two inputs, no flags - /super-task <brief.md> [<parent-id>]. Touches no GitHub and no git. Use when the user says "super-task", "/super-task", "new task from brief", "add a task", or "make this brief a task".
---

# /super-task — a brief file becomes a task

```
/super-task <brief.md> [<parent-id>]
```

Two positional inputs at most, no flags. `<brief.md>` is any Markdown file; `<parent-id>` is a
task ID already in FEATURES.md (`T-0007`, `T-0007-1`). The script that does the work is shared
with super-collect:

```bash
T=.claude/skills/super-collect/scripts/collect_tasks.py
```

## Steps

1. **Plan (dry run).** `python3 $T new --brief <brief.md> [--parent <parent-id>] --root .`
   (add `--dir <collect.tasks.dir>` when the super-board config sets one; default `tasks`)
   prints `{"status": "dry-run", "id", "path", "feature", "parent"}` and writes nothing.
   Exit 2 prints `{"status": "error", "error": …}`: show the error as-is and stop. That covers a
   missing, unreadable or empty brief, a parent that is not `T-<nnnn>[-k…]`, a parent not in
   FEATURES.md, a broken FEATURES.md marker block, a target file that already exists, and a
   brief that is already a task file in `tasks/` (super-collect files that one as it is).
2. **Show** the ID, the path and the feature, and ask to go on.
3. **Write.** On confirm, rerun the same command with `--yes`. It:
   - writes `tasks/[<feature>/]T-<id>-<slug>.md` — front matter `id`, `parent`, `feature`, `type`,
     `priority` (the brief's own front matter supplies `feature`, `type`, `priority`; its other
     keys are dropped), then the brief's body unchanged (never overwrites a file);
   - adds a `New` row under the feature in FEATURES.md (text outside the markers is kept);
   - appends `<date> · <id> created from <brief> · parent <id>` to DECISIONS.md.
   The brief is copied, not moved.
4. **Report** in three lines:

```
Task   T-0007-3 · tasks/checkout/T-0007-3-empty-cart-copy.md · Checkout
Parent T-0007
Next   /super-collect tasks
```

## Rules

- ID: with a parent, the parent's next child (`T-0007` → `T-0007-3`); without, the next
  top-level ID (`T-0012`). IDs are never reused.
- Feature: the brief's own `feature:` front matter, else the parent's feature, else `Ungrouped`
  (no subfolder). `type` / `priority` from the brief, else `feature` / `medium`.
- Never touches GitHub or git: no issue, no card, no add, no commit. `/super-collect tasks`
  files the task and keeps its FEATURES.md row in step with the board.
- Never edits the brief, an existing task file, or anything outside the FEATURES.md block.
