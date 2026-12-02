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


if __name__ == "__main__":
    unittest.main()
