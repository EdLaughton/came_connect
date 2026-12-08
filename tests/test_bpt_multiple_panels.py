"""Regression tests for the multi-panel configuration parser."""
import importlib.util
from pathlib import Path
import sys
import unittest

path = Path(__file__).resolve().parents[1] / "custom_components/came_connect/bpt_panels.py"
spec = importlib.util.spec_from_file_location("bpt_panels_test_module", path)
module = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = module
spec.loader.exec_module(module)
parse_panels = module.parse_panels


class TestPanelSelection(unittest.TestCase):
    def test_empty(self):
        self.assertEqual(parse_panels(" \n"), ())

    def test_two_panels(self):
        panels = parse_panels("Outer | 100 | 0000000a\nInner | 100 | 0000000b")
        self.assertEqual([p.name for p in panels], ["Outer", "Inner"])
        self.assertEqual([p.panel_addr for p in panels], ["0000000A", "0000000B"])

    def test_duplicate(self):
        with self.assertRaises(ValueError):
            parse_panels("A | 100 | 0000000a\nB | 100 | 0000000A")

    def test_invalid(self):
        for value in ("A | 100", "A | x | 00000000", "A | 100 | bad", " | 100 | 00000000"):
            with self.subTest(value=value), self.assertRaises(ValueError):
                parse_panels(value)


if __name__ == "__main__":
    unittest.main()
