# /super-task

Turns a brief file into a task in `./tasks/` with an ID, and adds a `New` row for it to
FEATURES.md. `/super-collect tasks` then files it onto the board.

## Usage

| Command | Does |
|---|---|
| `/super-task briefs/export.md` | next top-level task, e.g. `T-0012` |
| `/super-task briefs/copy.md T-0007` | next child of `T-0007`, e.g. `T-0007-3` |

Dry run first: you see the ID and path, then confirm. The brief is copied, never moved, and no
file is overwritten. No GitHub, no git.

## Install

Ships in the super-board pack under `skills/super-task/`; it runs
`.claude/skills/super-collect/scripts/collect_tasks.py new`, so it needs super-collect installed
(the pack installs both). Python 3, stdlib only.

Tests: `python3 tests/test_collect_tasks.py` (offline, in `tests/run-safety.sh`).
