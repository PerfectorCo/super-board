"""super-collect's `tasks` source (collect_tasks.py) and its FEATURES.md / DECISIONS.md ledger.

core   — task IDs (T-0001, T-0007-1), the FEATURES.md marker block round trip, front matter
new    — a brief file becomes tasks/[<feature>/]T-<id>-<slug>.md plus a `New` row (/super-task)
list   — candidates from FEATURES.md first: new, changed, reopen; missing files; ignores
sync   — board column wins; a card not on the board is `Off board`, never deleted
write  — dry run writes nothing; user text outside the markers kept; never runs git

Offline: temp project dirs only, no GitHub, no git.

    python3 tests/test_collect_tasks.py
"""
from __future__ import annotations

import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

KIT = Path(__file__).resolve().parents[1]
CLI = KIT / "skills/super-collect/scripts/collect_tasks.py"

_spec = importlib.util.spec_from_file_location("collect_tasks", CLI)
ct = importlib.util.module_from_spec(_spec)
sys.modules["collect_tasks"] = ct
_spec.loader.exec_module(ct)

HEADER = "| ID | Task | Status | Card | Parent | PR | Hash | Updated |\n|---|---|---|---|---|---|---|---|\n"

LEDGER = (
    "# Features\n\n"
    "Anything outside the markers is yours; super-collect only rewrites the block.\n\n"
    "<!-- super-collect:tasks:begin -->\n"
    "## Checkout\n\n"
    + HEADER +
    "| T-0004 | tasks/checkout/T-0004-empty-cart.md | Done | #412 | — | #415 | 3f9a1c2e | 2026-11-20 |\n"
    "| T-0004-1 | tasks/checkout/T-0004-empty-cart.md | Building | #431 | T-0004 | #433 | 9b21e0f4 | 2026-12-02 |\n"
    "\n"
    "## Ungrouped\n\n"
    + HEADER +
    "| T-0009 | tasks/export-csv.md | Backlog · triage | #418 | — | — | 77b0d4aa | 2026-12-02 |\n"
    "<!-- super-collect:tasks:end -->\n"
    "\nMy own notes after the block.\n"
)


class Core(unittest.TestCase):
    def test_next_top_id(self):
        self.assertEqual(ct.next_top_id([]), "T-0001")
        self.assertEqual(ct.next_top_id(["T-0007", "T-0007-3", "T-0002"]), "T-0008")
        self.assertEqual(ct.next_top_id(["T-9999"]), "T-10000")

    def test_next_child_id(self):
        ids = ["T-0007", "T-0007-1", "T-0007-2", "T-0007-1-1", "T-0008-5"]
        self.assertEqual(ct.next_child_id("T-0007", ids), "T-0007-3")
        self.assertEqual(ct.next_child_id("T-0007-1", ids), "T-0007-1-2")
        self.assertEqual(ct.next_child_id("T-0009", ids), "T-0009-1")

    def test_id_grammar(self):
        for ok in ["T-0001", "T-0007-1", "T-10000-2-3"]:
            self.assertRegex(ok, ct.ID_RE)
        for bad in ["T-1", "T-001", "t-0001", "T-0001-", "T-0001-a"]:
            self.assertNotRegex(bad, ct.ID_RE)

    def test_ledger_round_trip(self):
        led = ct.parse_ledger(LEDGER)
        self.assertEqual([r.id for r in led.rows], ["T-0004", "T-0004-1", "T-0009"])
        self.assertEqual(led.rows[1].parent, "T-0004")
        self.assertEqual(led.rows[1].feature, "Checkout")
        self.assertEqual(led.rows[0].card, "#412")
        self.assertEqual(led.rows[2].pr, "—")
        self.assertEqual(ct.render_ledger(led), LEDGER)

    def test_pipe_in_path_round_trips(self):
        row = ct.Row("T-0001", "tasks/a|b.md", "New", "—", "—", "—", "deadbeef", "2026-12-02", "Ungrouped")
        led = ct.Ledger("# Features\n\n", [row], [], "\n")
        text = ct.render_ledger(led)
        self.assertIn("tasks/a\\|b.md", text)
        again = ct.parse_ledger(text)
        self.assertEqual(again.rows, [row])
        self.assertEqual(again.bad, [])
        self.assertEqual(ct.render_ledger(again), text)

    def test_broken_markers_raise(self):
        with self.assertRaises(ct.LedgerError):
            ct.parse_ledger("# F\n<!-- super-collect:tasks:begin -->\n## X\n")
        with self.assertRaises(ct.LedgerError):
            ct.parse_ledger("<!-- super-collect:tasks:end -->\n<!-- super-collect:tasks:begin -->\n")

    def test_no_markers(self):
        led = ct.parse_ledger("# Features\n\nnotes\n")
        self.assertEqual((led.before, led.rows, led.bad, led.after), ("# Features\n\nnotes\n", [], [], ""))

    def test_bad_row_kept(self):
        text = LEDGER.replace("| T-0004-1 |", "| junk |\n| T-0004-1 |")
        led = ct.parse_ledger(text)
        self.assertEqual(led.bad, [("Checkout", "| junk |")])
        self.assertEqual([r.id for r in led.rows], ["T-0004", "T-0004-1", "T-0009"])
        out = ct.render_ledger(led)
        self.assertIn("| #433 | 9b21e0f4 | 2026-12-02 |\n| junk |\n\n## Ungrouped", out)
        self.assertEqual(ct.render_ledger(ct.parse_ledger(out)), out)

    def test_groups_sorted_ungrouped_last(self):
        rows = [ct.Row("T-0010", "tasks/z.md", "New", "—", "—", "—", "aa", "d", "Ungrouped"),
                ct.Row("T-0002", "tasks/b/x.md", "New", "—", "—", "—", "aa", "d", "Billing"),
                ct.Row("T-0001-10", "tasks/a/y.md", "New", "—", "T-0001", "—", "aa", "d", "Auth"),
                ct.Row("T-0001-2", "tasks/a/y.md", "New", "—", "T-0001", "—", "aa", "d", "Auth")]
        out = ct.render_ledger(ct.Ledger("", rows, [], ""))
        self.assertLess(out.index("## Auth"), out.index("## Billing"))
        self.assertLess(out.index("## Billing"), out.index("## Ungrouped"))
        self.assertLess(out.index("| T-0001-2 |"), out.index("| T-0001-10 |"))

    def test_front_matter_and_slug(self):
        fm, body = ct.front_matter("---\nid: T-0007-1\nfeature: Checkout   # x\n---\n# Hi\n")
        self.assertEqual(fm, {"id": "T-0007-1", "feature": "Checkout"})
        self.assertEqual(body, "# Hi\n")
        self.assertEqual(ct.front_matter("# No fm\n"), ({}, "# No fm\n"))
        self.assertEqual(ct.slugify("Empty cart: checkout 500!"), "empty-cart-checkout-500")
        self.assertLessEqual(len(ct.slugify("word " * 40)), 50)
        self.assertFalse(ct.slugify("word " * 40).endswith("-"))

    def test_file_hash(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "a.md"
            p.write_bytes(b"hello\n")
            self.assertEqual(ct.file_hash(p), "5891b5b5")

    def test_append_decisions_creates_file(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            ct.append_decisions(root, ["a"])
            self.assertEqual((root / "DECISIONS.md").read_text(), "# Decisions\n\n- a\n")
            ct.append_decisions(root, ["b"])
            self.assertEqual((root / "DECISIONS.md").read_text(), "# Decisions\n\n- a\n- b\n")


def run(*args, env=None):
    """Run the CLI; return (exit code, parsed stdout JSON or raw text)."""
    p = subprocess.run([sys.executable, str(CLI), *map(str, args)], capture_output=True, text=True, env=env)
    try:
        return p.returncode, json.loads(p.stdout)
    except ValueError:
        return p.returncode, p.stdout + p.stderr


def row(id_, task, status="New", card="—", parent="—", pr="—", hash_="00000000", feature="Ungrouped"):
    return ct.Row(id_, task, status, card, parent, pr, hash_, "2026-11-01", feature)


def seed(root: Path, rows) -> None:
    (root / "FEATURES.md").write_text(ct.render_ledger(ct.Ledger("# Features\n\n", list(rows), [], "\n")))


class Project(unittest.TestCase):
    def setUp(self):
        self._d = tempfile.TemporaryDirectory()
        self.root = Path(self._d.name) / "proj"
        self.root.mkdir()
        self.brief = Path(self._d.name) / "brief.md"
        self.brief.write_text("# Export CSV\nbody\n")

    def tearDown(self):
        self._d.cleanup()


class New(Project):
    def new(self, *extra, yes=True):
        args = ["new", "--brief", self.brief, "--root", self.root, "--today", "2026-12-02", *extra]
        return run(*args, *(["--yes"] if yes else []))

    def test_new_top_level(self):
        rc, out = self.new()
        self.assertEqual((rc, out["id"], out["path"]), (0, "T-0001", "tasks/T-0001-export-csv.md"), out)
        self.assertEqual(out["status"], "ok")
        self.assertTrue(self.brief.exists())  # copied, not moved
        task = (self.root / out["path"]).read_text()
        self.assertEqual(task, "---\nid: T-0001\nfeature: Ungrouped\ntype: feature\npriority: medium\n---\n# Export CSV\nbody\n")
        features = (self.root / "FEATURES.md").read_text()
        self.assertIn("| T-0001 | tasks/T-0001-export-csv.md | New | — | — | — | %s | 2026-12-02 |"
                      % ct.file_hash(self.root / out["path"]), features)
        self.assertTrue(features.startswith("# Features\n\n" + ct.BEGIN))
        self.assertEqual((self.root / "DECISIONS.md").read_text(),
                         "# Decisions\n\n- 2026-12-02 · T-0001 created from %s\n" % self.brief)

    def test_new_child_inherits_feature(self):
        seed(self.root, [row("T-0007", "tasks/checkout/T-0007-cart.md", "Done", "#412", feature="Checkout")])
        rc, out = self.new("--parent", "T-0007")
        self.assertEqual((rc, out["id"], out["feature"], out["parent"]), (0, "T-0007-1", "Checkout", "T-0007"), out)
        self.assertEqual(out["path"], "tasks/checkout/T-0007-1-export-csv.md")
        fm, _ = ct.front_matter((self.root / out["path"]).read_text())
        self.assertEqual(list(fm.items()), [("id", "T-0007-1"), ("parent", "T-0007"), ("feature", "Checkout"),
                                            ("type", "feature"), ("priority", "medium")])
        led = ct.parse_ledger((self.root / "FEATURES.md").read_text())
        child = [r for r in led.rows if r.id == "T-0007-1"][0]
        self.assertEqual((child.feature, child.parent, child.status), ("Checkout", "T-0007", "New"))
        self.assertIn("· parent T-0007", (self.root / "DECISIONS.md").read_text())

    def test_new_brief_front_matter_wins(self):
        self.brief.write_text("---\nfeature: Billing\ntype: bug\npriority: high\nowner: me\n---\n# Refund fails\nx\n")
        rc, out = self.new()
        self.assertEqual((rc, out["path"]), (0, "tasks/billing/T-0001-refund-fails.md"), out)
        self.assertEqual((self.root / out["path"]).read_text(),
                         "---\nid: T-0001\nfeature: Billing\ntype: bug\npriority: high\n---\n# Refund fails\nx\n")

    def test_new_slug_from_file_name(self):
        self.brief.write_text("no heading here\n")
        rc, out = self.new()
        self.assertEqual((rc, out["path"]), (0, "tasks/T-0001-brief.md"), out)

    def test_new_second_child_increments(self):
        seed(self.root, [row("T-0007", "tasks/checkout/T-0007-cart.md", "Done", "#412", feature="Checkout")])
        rc1, a = self.new("--parent", "T-0007")
        rc2, b = self.new("--parent", "T-0007")
        self.assertEqual((rc1, rc2, a["id"], b["id"]), (0, 0, "T-0007-1", "T-0007-2"))
        self.assertNotEqual(a["path"], b["path"])
        self.assertTrue((self.root / a["path"]).exists() and (self.root / b["path"]).exists())

    def test_new_unknown_parent(self):
        rc, out = self.new("--parent", "T-0099")
        self.assertEqual(rc, 2, out)
        self.assertEqual(out["status"], "error")
        self.assertEqual(sorted(p.name for p in self.root.iterdir()), [])

    def test_new_bad_parent_format(self):
        rc, out = self.new("--parent", "7")
        self.assertEqual(rc, 2, out)
        self.assertEqual(out["status"], "error")

    def test_new_empty_brief(self):
        self.brief.write_text("  \n")
        rc, out = self.new()
        self.assertEqual(rc, 2, out)
        rc, out = run("new", "--brief", self.root / "nope.md", "--root", self.root, "--yes")
        self.assertEqual(rc, 2, out)
        self.assertEqual(sorted(p.name for p in self.root.iterdir()), [])

    def test_new_dry_run_writes_nothing(self):
        rc, out = self.new(yes=False)
        self.assertEqual((rc, out["status"], out["id"]), (0, "dry-run", "T-0001"), out)
        self.assertEqual(sorted(p.name for p in self.root.iterdir()), [])

    def test_new_ids_see_task_files(self):
        (self.root / "tasks/sub").mkdir(parents=True)
        (self.root / "tasks/T-0005-x.md").write_text("# x\n")
        (self.root / "tasks/sub/other.md").write_text("---\nid: T-0006\n---\n# y\n")
        rc, out = self.new()
        self.assertEqual((rc, out["id"]), (0, "T-0007"), out)

    def test_new_never_overwrites(self):
        (self.root / "tasks").mkdir()
        seed(self.root, [row("T-0001", "tasks/elsewhere.md")])
        target = self.root / "tasks/T-0002-export-csv.md"
        target.write_text("mine\n")
        # T-0002 is taken by the file-name prefix, so the next ID moves on; the file is untouched
        rc, out = self.new()
        self.assertEqual((rc, out["id"]), (0, "T-0003"), out)
        self.assertEqual(target.read_text(), "mine\n")

    def test_new_broken_markers_exit_2(self):
        (self.root / "FEATURES.md").write_text(ct.BEGIN + "\n")
        rc, out = self.new()
        self.assertEqual(rc, 2, out)
        self.assertFalse((self.root / "tasks").exists())

    def test_bad_args_exit_64(self):
        rc, _ = run("new", "--root", self.root)
        self.assertEqual(rc, 64)
        rc, _ = run("bogus")
        self.assertEqual(rc, 64)


class List(Project):
    def put(self, rel, text="# A task\nbody\n"):
        p = self.root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text)
        return ct.file_hash(p)

    def ls(self):
        rc, out = run("list", "--root", self.root)
        self.assertEqual(rc, 0, out)
        return out

    def test_list_settled_unchanged_skipped(self):
        h = self.put("tasks/a.md")
        seed(self.root, [row("T-0001", "tasks/a.md", "Backlog", "#412", hash_=h)])
        out = self.ls()
        self.assertEqual((out["status"], out["candidates"], out["unchanged"], out["missing"]), ("read", [], 1, []))

    def test_list_new_row_retried(self):
        h = self.put("tasks/a.md")
        seed(self.root, [row("T-0001", "tasks/a.md", "New", hash_=h)])
        c = self.ls()["candidates"]
        self.assertEqual([(x["id"], x["change"], x["card"]) for x in c], [("T-0001", "new", None)])

    def test_list_changed_open_card(self):
        self.put("tasks/checkout/a.md", "---\ntype: bug\npriority: high\n---\n# Cart 500\n")
        seed(self.root, [row("T-0001", "tasks/checkout/a.md", "Building", "#412")])
        c = self.ls()["candidates"][0]
        self.assertEqual((c["change"], c["card"], c["id"], c["fingerprint"]), ("changed", "#412", "T-0001", "task|T-0001"))
        self.assertEqual((c["title"], c["type"], c["priority"], c["feature"]), ("Cart 500", "bug", "high", "Ungrouped"))
        self.assertEqual(c["hash"], ct.file_hash(self.root / "tasks/checkout/a.md"))

    def test_list_reopen_done(self):
        self.put("tasks/checkout/T-0004-empty-cart.md", "---\nid: T-0004\n---\n# Empty cart, again\n")
        seed(self.root, [row("T-0004", "tasks/checkout/T-0004-empty-cart.md", "Done", "#412", feature="Checkout"),
                         row("T-0004-1", "tasks/checkout/T-0004-empty-cart.md", "Done", "#431", parent="T-0004",
                             feature="Checkout")])
        out = self.ls()
        self.assertEqual(len(out["candidates"]), 1, out)
        c = out["candidates"][0]
        self.assertEqual((c["change"], c["id"], c["parent"], c["parent_card"]), ("reopen", "T-0004-2", "T-0004", "#412"))
        self.assertEqual((c["feature"], c["fingerprint"], c["card"]), ("Checkout", "task|T-0004-2", None))

    def test_list_reopen_off_board(self):
        self.put("tasks/a.md")
        seed(self.root, [row("T-0001", "tasks/a.md", "Off board", "#9")])
        c = self.ls()["candidates"][0]
        self.assertEqual((c["change"], c["id"], c["parent_card"]), ("reopen", "T-0001-1", "#9"))

    def test_list_changed_no_card_is_new(self):
        self.put("tasks/a.md")
        seed(self.root, [row("T-0001", "tasks/a.md", "Dropped")])
        c = self.ls()["candidates"][0]
        self.assertEqual((c["change"], c["id"]), ("new", "T-0001"))

    def test_list_rename_with_id_safe(self):
        h = self.put("tasks/moved/x.md", "---\nid: T-0001\n---\n# A\n")
        seed(self.root, [row("T-0001", "tasks/old.md", "Backlog", "#412", hash_=h)])
        out = self.ls()
        self.assertEqual((out["candidates"], out["unchanged"], out["missing"]), ([], 1, []))

    def test_list_deleted_file_missing(self):
        (self.root / "tasks").mkdir()
        seed(self.root, [row("T-0001", "tasks/gone.md", "Backlog", "#412"),
                         row("T-0002", "tasks/gone2.md", "Missing", "#413")])
        out = self.ls()
        self.assertEqual((out["candidates"], out["missing"]), ([], ["T-0001"]))

    def test_list_missing_file_returns(self):
        h = self.put("tasks/back.md")
        seed(self.root, [row("T-0001", "tasks/back.md", "Missing", "#412", hash_=h),
                         row("T-0002", "tasks/back2.md", "Missing", hash_=self.put("tasks/back2.md"))])
        c = {x["id"]: x["change"] for x in self.ls()["candidates"]}
        self.assertEqual(c, {"T-0001": "changed", "T-0002": "new"})

    def test_list_two_handwritten_get_two_ids(self):
        self.put("tasks/a.md")
        self.put("tasks/b.md", "no heading\n")
        c = self.ls()["candidates"]
        self.assertEqual([(x["id"], x["path"], x["title"], x["change"]) for x in c],
                         [("T-0001", "tasks/a.md", "A task", "new"), ("T-0002", "tasks/b.md", "b", "new")])
        self.assertEqual((c[0]["type"], c[0]["priority"], c[0]["parent"]), ("feature", "medium", None))

    def test_list_feature_from_subfolder(self):
        self.put("tasks/checkout/a.md")
        self.assertEqual(self.ls()["candidates"][0]["feature"], "checkout")

    def test_list_child_parent_card(self):
        self.put("tasks/T-0007-1-x.md", "---\nid: T-0007-1\nparent: T-0007\n---\n# X\n")
        self.put("tasks/T-0008-1-y.md", "---\nid: T-0008-1\nparent: T-0008\n---\n# Y\n")
        seed(self.root, [row("T-0007", "tasks/T-0007-p.md", "Done", "#412"), row("T-0008", "tasks/T-0008-q.md", "New")])
        (self.root / "tasks/T-0007-p.md").write_text("x")
        (self.root / "tasks/T-0008-q.md").write_text("y")
        c = {x["id"]: x for x in self.ls()["candidates"]}
        self.assertEqual((c["T-0007-1"]["parent"], c["T-0007-1"]["parent_card"]), ("T-0007", "#412"))
        self.assertEqual((c["T-0008-1"]["parent"], c["T-0008-1"]["parent_card"]), ("T-0008", None))

    def test_list_ignores(self):
        for rel in ["tasks/README.md", "tasks/_draft.md", "tasks/.x.md", "tasks/done/a.md", "tasks/notes.txt"]:
            self.put(rel)
        self.put("tasks/real.md")
        self.assertEqual([x["path"] for x in self.ls()["candidates"]], ["tasks/real.md"])

    def test_list_no_dir(self):
        self.assertEqual(self.ls(), {"status": "empty"})

    def test_list_broken_markers_exit_2(self):
        self.put("tasks/a.md")
        (self.root / "FEATURES.md").write_text(ct.END + "\n")
        rc, out = run("list", "--root", self.root)
        self.assertEqual(rc, 2, out)


def item(n, status, labels=(), prs=()):
    return {"status": status, "labels": list(labels), "content": {"number": n, "type": "Issue"},
            "linked pull requests": [f"https://github.com/o/r/pull/{p}" for p in prs]}


class SyncWrite(Project):
    def board(self, *items):
        p = Path(self._d.name) / "board.json"
        p.write_text(json.dumps({"items": list(items)}))
        return p

    def results(self, *items):
        p = Path(self._d.name) / "results.json"
        p.write_text(json.dumps(list(items)))
        return p

    def write(self, results, *extra, yes=True):
        return run("write", "--results", results, "--root", self.root, "--today", "2026-12-02", *extra,
                   *(["--yes"] if yes else []))

    def test_sync_board_wins(self):
        seed(self.root, [row("T-0001", "tasks/a.md", "Backlog", "#412"),
                         row("T-0002", "tasks/b.md", "Backlog · triage", "#418"),
                         row("T-0003", "tasks/c.md", "Duplicate of #412"),
                         row("T-0004", "tasks/d.md", "New")])
        before = (self.root / "FEATURES.md").read_text()
        rc, out = run("sync", "--board", self.board(item(412, "Building", prs=[414, 415]),
                                                    item(418, "Backlog", ["needs-triage"])), "--root", self.root)
        self.assertEqual(rc, 0, out)
        self.assertEqual(out["changes"], [{"id": "T-0001", "from": "Backlog", "to": "Building", "pr": "#415"},
                                          {"id": "T-0003", "from": "Duplicate of #412",
                                           "to": "Duplicate of #412 · Building", "pr": "—"}])
        self.assertEqual((self.root / "FEATURES.md").read_text(), before)  # sync is read-only

    def test_sync_missing_card_off_board(self):
        seed(self.root, [row("T-0001", "tasks/a.md", "Review", "#500"), row("T-0002", "tasks/b.md", "Missing", "#501")])
        rc, out = run("sync", "--board", self.board(item(1, "Done")), "--root", self.root)
        self.assertEqual(out["changes"], [{"id": "T-0001", "from": "Review", "to": "Off board", "pr": "—"}])
        rc, out = self.write(self.results(), "--board", self.board(item(1, "Done")))
        self.assertEqual(rc, 0, out)
        led = ct.parse_ledger((self.root / "FEATURES.md").read_text())
        self.assertEqual([(r.id, r.status, r.card) for r in led.rows],
                         [("T-0001", "Off board", "#500"), ("T-0002", "Missing", "#501")])
        self.assertIn("- 2026-12-02 · T-0001 → Review → Off board\n", (self.root / "DECISIONS.md").read_text())

    def test_write_dry_run_writes_nothing(self):
        seed(self.root, [row("T-0001", "tasks/a.md")])
        before = (self.root / "FEATURES.md").read_text()
        res = self.results({"id": "T-0001", "path": "tasks/a.md", "feature": "Ungrouped", "parent": None,
                            "hash": "11111111", "verdict": "filed", "card": 412, "dup_of": None,
                            "reason": "verifier: real", "parent_link": None})
        rc, out = self.write(res, yes=False)
        self.assertEqual((rc, out["status"]), (0, "dry-run"), out)
        self.assertIn("| T-0001 | tasks/a.md | Backlog | #412 |", out["features"])
        self.assertEqual(out["decisions"], ["2026-12-02 · T-0001 (tasks/a.md) → filed #412 (feature) · verifier: real"])
        self.assertEqual((self.root / "FEATURES.md").read_text(), before)
        self.assertFalse((self.root / "DECISIONS.md").exists())

    def test_write_filed_and_decisions(self):
        res = self.results(
            {"id": "T-0001", "path": "tasks/a.md", "feature": "Checkout", "parent": None, "hash": "11111111",
             "verdict": "filed", "card": "#412", "type": "bug", "reason": "verifier: real, not on board"},
            {"id": "T-0002", "path": "tasks/b.md", "feature": "Ungrouped", "hash": "22222222",
             "verdict": "needs-triage", "card": 418, "reason": ""},
            {"id": "T-0003", "path": "tasks/c.md", "hash": "33333333", "verdict": "duplicate", "dup_of": 301},
            {"id": "T-0004", "path": "tasks/d.md", "hash": "44444444", "verdict": "dropped",
             "reason": "already fixed in PR #377"},
            {"id": "T-0005", "path": "tasks/e.md", "hash": "55555555", "verdict": "failed", "reason": "gh 502"})
        rc, out = self.write(res, "--board", self.board(item(412, "Ready"), item(301, "QA")))
        self.assertEqual((rc, out), (0, {"status": "written", "rows": 5, "decisions": 5}))
        led = ct.parse_ledger((self.root / "FEATURES.md").read_text())
        got = {r.id: (r.status, r.card, r.hash, r.feature, r.updated) for r in led.rows}
        self.assertEqual(got["T-0001"], ("Ready", "#412", "11111111", "Checkout", "2026-12-02"))
        self.assertEqual(got["T-0002"][:2], ("Backlog · triage", "#418"))
        self.assertEqual(got["T-0003"][:2], ("Duplicate of #301 · QA", "—"))
        self.assertEqual(got["T-0004"][:2], ("Dropped", "—"))
        self.assertEqual(got["T-0005"][:2], ("New", "—"))
        self.assertEqual((self.root / "DECISIONS.md").read_text(), "# Decisions\n\n"
            "- 2026-12-02 · T-0001 (tasks/a.md) → filed #412 (bug) · verifier: real, not on board\n"
            "- 2026-12-02 · T-0002 (tasks/b.md) → needs-triage #418\n"
            "- 2026-12-02 · T-0003 (tasks/c.md) → duplicate of #301\n"
            "- 2026-12-02 · T-0004 (tasks/d.md) → dropped · already fixed in PR #377\n"
            "- 2026-12-02 · T-0005 (tasks/e.md) → filing failed · gh 502\n")

    def test_write_commented_and_missing(self):
        seed(self.root, [row("T-0001", "tasks/a.md", "Building", "#412", hash_="aaaaaaaa"),
                         row("T-0002", "tasks/b.md", "Review", "#413")])
        res = self.results({"id": "T-0001", "path": "tasks/a.md", "hash": "bbbbbbbb", "verdict": "commented",
                            "card": "#412"},
                           {"id": "T-0002", "verdict": "missing"})
        rc, out = self.write(res)
        led = ct.parse_ledger((self.root / "FEATURES.md").read_text())
        self.assertEqual([(r.status, r.hash) for r in led.rows], [("Building", "bbbbbbbb"), ("Missing", "00000000")])
        d = (self.root / "DECISIONS.md").read_text()
        self.assertIn("T-0001 (tasks/a.md) → file changed, commented on #412", d)
        self.assertIn("T-0002 (tasks/b.md) → file missing", d)

    def test_write_reopen_child_row(self):
        seed(self.root, [row("T-0004", "tasks/x.md", "Done", "#412", feature="Checkout")])
        res = self.results({"id": "T-0004-1", "path": "tasks/x.md", "feature": "Checkout", "parent": "T-0004",
                            "hash": "cccccccc", "verdict": "filed", "card": 431, "change": "reopen",
                            "reason": "file changed after Done", "parent_link": "failed"})
        rc, out = self.write(res, "--board", self.board(item(412, "Done")))
        self.assertEqual(rc, 0, out)
        led = ct.parse_ledger((self.root / "FEATURES.md").read_text())
        child = [r for r in led.rows if r.id == "T-0004-1"][0]
        # the link failed, so it stays pending and `list` offers it again
        self.assertEqual((child.parent, child.card, child.status, child.task),
                         ("T-0004 · link pending", "#431", "Backlog", "tasks/x.md"))
        self.assertEqual([r.status for r in led.rows if r.id == "T-0004"], ["Done"])
        self.assertIn("- 2026-12-02 · T-0004-1 (tasks/x.md) → reopened from T-0004, filed #431 (child of #412)"
                      " · parent link failed · file changed after Done\n", (self.root / "DECISIONS.md").read_text())

    def test_write_filed_card_not_yet_on_board(self):
        # the snapshot is taken before filing: a card filed this run is not "Off board"
        res = self.results({"id": "T-0001", "path": "tasks/a.md", "hash": "1", "verdict": "filed", "card": 999})
        rc, out = self.write(res, "--board", self.board(item(1, "Done")))
        led = ct.parse_ledger((self.root / "FEATURES.md").read_text())
        self.assertEqual(led.rows[0].status, "Backlog")

    def test_write_keeps_text_outside_markers(self):
        (self.root / "FEATURES.md").write_text(LEDGER)
        rc, out = self.write(self.results({"id": "T-0009", "path": "tasks/export-csv.md", "hash": "77b0d4aa",
                                           "verdict": "commented", "card": "#418"}))
        self.assertEqual(rc, 0, out)
        text = (self.root / "FEATURES.md").read_text()
        b, e = LEDGER.index(ct.BEGIN), LEDGER.index(ct.END) + len(ct.END)
        self.assertTrue(text.startswith(LEDGER[:b]))
        self.assertTrue(text.endswith(LEDGER[e:]))

    def test_write_appends_block_to_plain_file(self):
        (self.root / "FEATURES.md").write_text("# My features\n\nhand notes\n")
        rc, out = self.write(self.results({"id": "T-0001", "path": "tasks/a.md", "hash": "1", "verdict": "dropped"}))
        text = (self.root / "FEATURES.md").read_text()
        self.assertTrue(text.startswith("# My features\n\nhand notes\n\n" + ct.BEGIN), text)

    def test_write_creates_ledger(self):
        rc, out = self.write(self.results({"id": "T-0001", "path": "tasks/a.md", "hash": "1", "verdict": "dropped"}))
        self.assertEqual(rc, 0, out)
        text = (self.root / "FEATURES.md").read_text()
        self.assertTrue(text.startswith("# Features\n\n" + ct.BEGIN + "\n## Ungrouped\n"), text)
        self.assertTrue(text.endswith(ct.END + "\n"))

    def test_write_broken_markers_exit_2(self):
        (self.root / "FEATURES.md").write_text("x\n" + ct.BEGIN + "\n")
        rc, out = self.write(self.results({"id": "T-0001", "path": "tasks/a.md", "hash": "1", "verdict": "dropped"}))
        self.assertEqual(rc, 2, out)
        self.assertEqual((self.root / "FEATURES.md").read_text(), "x\n" + ct.BEGIN + "\n")
        self.assertFalse((self.root / "DECISIONS.md").exists())

    def test_write_never_runs_git(self):
        stub = Path(self._d.name) / "bin"
        stub.mkdir()
        marker = Path(self._d.name) / "git-ran"
        (stub / "git").write_text(f"#!/bin/sh\ntouch {marker}\n")
        (stub / "git").chmod(0o755)
        env = dict(os.environ, PATH=f"{stub}:{os.environ['PATH']}")
        res = self.results({"id": "T-0001", "path": "tasks/a.md", "hash": "1", "verdict": "filed", "card": 1})
        rc, out = run("write", "--results", res, "--root", self.root, "--yes", env=env)
        self.assertEqual(rc, 0, out)
        self.assertFalse(marker.exists())


class Docs(unittest.TestCase):
    EXEMPT = "':!FEATURES.md' ':!DECISIONS.md'"

    def test_skill_documents_tasks(self):
        s = (KIT / "skills/super-collect/SKILL.md").read_text()
        for needle in ["collect_tasks.py list", "collect_tasks.py write", "task|<id>", "--parent",
                       "FEATURES.md", "DECISIONS.md", "never committed", "/super-task", "### tasks",
                       "Duplicate", "Already done", "--source sentry|posthog|github|prs|architecture|custom|tasks"]:
            self.assertIn(needle, s)
        head = s.split("---", 2)[1]
        self.assertIn("tasks (hand-written task files in ./tasks", head)

    def test_clean_tree_exemption_exact(self):
        for f in ["skills/super-board/references/run.md", "skills/super-build/SKILL.md", "skills/super-qa/SKILL.md"]:
            text = (KIT / f).read_text()
            self.assertIn(" -- . " + self.EXEMPT, text, f)
        # nothing wider: no other path is exempted anywhere
        for f in ["skills/super-board/references/run.md", "skills/super-build/SKILL.md", "skills/super-qa/SKILL.md",
                  "skills/super-collect/SKILL.md"]:
            for m in __import__("re").findall(r"':!([^']+)'", (KIT / f).read_text()):
                self.assertIn(m, ("FEATURES.md", "DECISIONS.md"), f)

    def test_schema_lists_tasks(self):
        s = (KIT / "skills/super-board/references/config-schema.json").read_text()
        self.assertIn('"tasks"', s)
        self.assertIn('"dir": "tasks"', s)


class ReviewFixes(SyncWrite):
    """Final-review findings: each test reproduces one."""

    def put(self, rel, text="# A task\nbody\n"):
        p = self.root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text)
        return ct.file_hash(p)

    def ls(self, *extra):
        rc, out = run("list", "--root", self.root, *extra)
        self.assertEqual(rc, 0, out)
        return out

    # 1 — a child's sub-issue link that could not be made at filing is retried
    def test_child_filed_without_link_is_pending_then_listed(self):
        seed(self.root, [row("T-0001", "tasks/T-0001-p.md", "Backlog", "#10")])
        res = self.results({"id": "T-0001-1", "path": "tasks/T-0001-1-c.md", "parent": "T-0001", "hash": "1",
                            "verdict": "filed", "card": 11, "parent_link": None})
        self.write(res)
        led = ct.parse_ledger((self.root / "FEATURES.md").read_text())
        child = [r for r in led.rows if r.id == "T-0001-1"][0]
        self.assertEqual(child.parent, "T-0001 · link pending")
        self.put("tasks/T-0001-p.md")
        self.put("tasks/T-0001-1-c.md", "---\nid: T-0001-1\nparent: T-0001\n---\n# C\n")
        out = self.ls()
        self.assertEqual(out["links"], [{"id": "T-0001-1", "card": "#11", "parent": "T-0001", "parent_card": "#10"}])
        self.write(self.results({"id": "T-0001-1", "verdict": "linked"}))
        led = ct.parse_ledger((self.root / "FEATURES.md").read_text())
        self.assertEqual([r.parent for r in led.rows if r.id == "T-0001-1"], ["T-0001"])
        self.assertIn("T-0001-1 (tasks/T-0001-1-c.md) → linked as a sub-issue of #10", (self.root / "DECISIONS.md").read_text())
        self.assertEqual(self.ls()["links"], [])

    def test_link_ok_is_not_pending(self):
        seed(self.root, [row("T-0001", "tasks/p.md", "Backlog", "#10")])
        self.write(self.results({"id": "T-0001-1", "path": "tasks/c.md", "parent": "T-0001", "hash": "1",
                                 "verdict": "filed", "card": 11, "parent_link": "ok"}))
        led = ct.parse_ledger((self.root / "FEATURES.md").read_text())
        self.assertEqual([r.parent for r in led.rows if r.id == "T-0001-1"], ["T-0001"])

    def test_pending_parent_still_resolves(self):
        # a pending marker never breaks parent lookups (new --parent, reopen origin, parent_card)
        seed(self.root, [row("T-0001", "tasks/p.md", "Backlog", "#10"),
                         row("T-0001-1", "tasks/c.md", "Building", "#11", parent="T-0001 · link pending")])
        self.put("tasks/p.md"); self.put("tasks/c.md", "changed\n")
        c = {x["id"]: x for x in self.ls()["candidates"]}
        self.assertEqual((c["T-0001-1"]["parent"], c["T-0001-1"]["parent_card"]), ("T-0001", "#10"))

    # 2 — a brief already inside tasks/ would be filed twice
    def test_new_refuses_brief_inside_tasks(self):
        self.put("tasks/export.md", "# Export\n")
        rc, out = run("new", "--brief", self.root / "tasks/export.md", "--root", self.root, "--yes")
        self.assertEqual(rc, 2, out)
        self.assertIn("already in tasks/", out["error"])
        self.assertFalse((self.root / "FEATURES.md").exists())

    # 3 — editing a Done /super-task child reopens that child, under its own card
    def test_reopen_child_with_own_file(self):
        seed(self.root, [row("T-0001", "tasks/T-0001-p.md", "Done", "#10"),
                         row("T-0001-1", "tasks/T-0001-1-c.md", "Done", "#11", parent="T-0001")])
        self.put("tasks/T-0001-p.md")
        (self.root / "FEATURES.md").write_text((self.root / "FEATURES.md").read_text().replace(
            "00000000", ct.file_hash(self.root / "tasks/T-0001-p.md"), 1))
        self.put("tasks/T-0001-1-c.md", "---\nid: T-0001-1\nparent: T-0001\n---\n# C, edited\n")
        c = self.ls()["candidates"]
        self.assertEqual([(x["change"], x["id"], x["parent"], x["parent_card"]) for x in c],
                         [("reopen", "T-0001-1-1", "T-0001-1", "#11")])

    # 4 — a Missing row whose file returns leaves Missing once written
    def test_missing_row_returns(self):
        h = self.put("tasks/a.md")
        seed(self.root, [row("T-0001", "tasks/a.md", "Missing", "#5", hash_=h)])
        self.write(self.results({"id": "T-0001", "path": "tasks/a.md", "hash": h, "verdict": "commented", "card": "#5"}),
                   "--board", self.board(item(5, "Building")))
        led = ct.parse_ledger((self.root / "FEATURES.md").read_text())
        self.assertEqual(led.rows[0].status, "Building")
        out = self.ls()
        self.assertEqual((out["candidates"], out["unchanged"]), ([], 1))

    # 5 — renaming a file with id: never hands its row to a new file at the old path
    def test_rename_then_new_file_at_old_path(self):
        h = self.put("tasks/renamed.md", "---\nid: T-0001\n---\n# A\n")
        seed(self.root, [row("T-0001", "tasks/T-0001-a.md", "Backlog", "#5", hash_=h)])
        self.put("tasks/T-0001-a.md", "# brand new\n")
        out = self.ls()
        self.assertEqual([(x["id"], x["path"], x["change"], x["card"]) for x in out["candidates"]],
                         [("T-0002", "tasks/T-0001-a.md", "new", None)])
        self.assertEqual(out["moved"], [{"id": "T-0001", "from": "tasks/T-0001-a.md", "to": "tasks/renamed.md"}])
        self.write(self.results({"id": "T-0001", "path": "tasks/renamed.md", "verdict": "moved"}))
        led = ct.parse_ledger((self.root / "FEATURES.md").read_text())
        self.assertEqual(led.rows[0].task, "tasks/renamed.md")
        self.assertIn("T-0001 → moved to tasks/renamed.md", (self.root / "DECISIONS.md").read_text())
        self.assertEqual(self.ls()["moved"], [])

    # 8 — an unreadable row keeps its ID and its file out of a second filing
    def test_bad_row_blocks_refiling(self):
        self.put("tasks/a.md")
        (self.root / "FEATURES.md").write_text("# Features\n\n" + ct.BEGIN + "\n## Ungrouped\n\n" + HEADER
            + "| T-0001 | tasks/a.md | Backlog | #5 | — | — | 0 |\n" + ct.END + "\n")
        out = self.ls()
        self.assertEqual(out["candidates"], [])
        self.assertEqual(out["bad"], ["| T-0001 | tasks/a.md | Backlog | #5 | — | — | 0 |"])
        rc, new = run("new", "--brief", self.brief, "--root", self.root)
        self.assertEqual(new["id"], "T-0002")

    # 9 — collect.tasks.dir is honoured by new as well as list
    def test_new_and_list_honour_dir(self):
        rc, out = run("new", "--brief", self.brief, "--root", self.root, "--dir", "todo", "--yes")
        self.assertEqual((rc, out["path"]), (0, "todo/T-0001-export-csv.md"), out)
        self.assertEqual([x["id"] for x in self.ls("--dir", "todo")["candidates"]], ["T-0001"])


class ReviewDocs(unittest.TestCase):
    def test_qa_clean_check_keeps_untracked_ok(self):
        s = (KIT / "skills/super-qa/SKILL.md").read_text()
        self.assertIn("git status --porcelain --untracked-files=no -- . ':!FEATURES.md' ':!DECISIONS.md'", s)

    def test_skill_documents_links_and_dir(self):
        s = (KIT / "skills/super-collect/SKILL.md").read_text()
        for needle in ["--link", "links", "moved", "--dir", "parents before children", '"verdict": "linked"']:
            self.assertIn(needle, s)
        self.assertIn("--dir", (KIT / "skills/super-task/SKILL.md").read_text())


if __name__ == "__main__":
    unittest.main()
