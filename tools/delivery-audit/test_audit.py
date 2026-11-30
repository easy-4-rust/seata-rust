"""Regression tests for omissions and false completion in the plan inventory."""
import unittest
from pathlib import Path
from unittest.mock import patch

from audit import ROOT, SOURCES, build, encoded, inventory


class InventoryTests(unittest.TestCase):
    def test_checked_box_is_not_runtime_proof(self):
        unit = inventory("plan.md", b"- [x] Tested elsewhere\n")["units"][0]
        self.assertEqual(unit["assessment"], "declared_checked_not_revalidated")

    def test_duplicate_requirements_keep_distinct_source_identity(self):
        units = inventory("plan.md", b"- [ ] Same\n- [ ] Same\n")["units"]
        self.assertEqual(len(units), 2)
        self.assertNotEqual(units[0]["id"], units[1]["id"])

    def test_examples_do_not_become_checklist_items(self):
        document = inventory("plan.md", b"## Phase 0\n```md\n- [x] example\n```\n")
        self.assertEqual(document["units"][1]["kind"], "code_or_diagram")
        self.assertEqual(document["units"][1]["assessment"], "not_revalidated")

    def test_nested_shorter_fence_does_not_end_example(self):
        document = inventory("plan.md", b"````md\n```\n- [x] example\n````\n")
        self.assertEqual(len(document["units"]), 1)
        self.assertEqual(document["units"][0]["line_end"], 4)

    def test_unclosed_fence_rejected(self):
        with self.assertRaisesRegex(ValueError, "Unclosed"):
            inventory("plan.md", b"```\nremaining scope\n")

    def test_prose_tables_and_diagrams_are_retained(self):
        raw = "# 范围\n\n必需的行为\n第二行\n\n| 功能 |\n|---|\n```mermaid\nA-->B\n```\n".encode()
        document = inventory("plan.md", raw)
        self.assertEqual([u["kind"] for u in document["units"]],
                         ["heading", "paragraph", "table_row", "table_row", "code_or_diagram"])
        self.assertEqual(document["units"][1]["sections"], ["范围"])

    def test_all_actual_phases_and_packages_remain_in_scope(self):
        report = build(ROOT)
        self.assertEqual([p["phase"] for p in report["phases"]], list(range(8)))
        self.assertEqual([p["work_package"] for p in report["work_packages"]],
                         [f"WP-{n:02}" for n in range(8)])
        self.assertFalse(report["whole_plan_complete"])
        self.assertEqual(report["verified_requirements"], 0)
        self.assertEqual(encoded(report), encoded(build(ROOT)))

    def test_missing_later_phase_is_rejected(self):
        originals = {ROOT / path: (ROOT / path).read_bytes() for path in SOURCES}
        originals[ROOT / SOURCES[0]] = originals[ROOT / SOURCES[0]].replace(
            "### Phase 5：".encode(), "### Removed Phase 5：".encode())
        with patch.object(Path, "read_bytes", lambda path: originals[path]):
            with self.assertRaisesRegex(ValueError, "Missing Phase 5"):
                build(ROOT)

    def test_missing_work_package_is_rejected(self):
        originals = {ROOT / path: (ROOT / path).read_bytes() for path in SOURCES}
        originals[ROOT / SOURCES[1]] = originals[ROOT / SOURCES[1]].replace(
            "### WP-07 —".encode(), "### Removed WP-07 —".encode())
        with patch.object(Path, "read_bytes", lambda path: originals[path]):
            with self.assertRaisesRegex(ValueError, "Missing WP-07"):
                build(ROOT)

    def test_changed_source_invalidates_exact_inventory(self):
        originals = {ROOT / path: (ROOT / path).read_bytes() for path in SOURCES}
        before = encoded(build(ROOT))
        originals[ROOT / SOURCES[0]] += "\n新增验收条件\n".encode()
        with patch.object(Path, "read_bytes", lambda path: originals[path]):
            self.assertNotEqual(before, encoded(build(ROOT)))


if __name__ == "__main__":
    unittest.main()
