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


if __name__ == "__main__":
    unittest.main()
