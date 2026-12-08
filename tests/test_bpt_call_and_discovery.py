"""Regression cases for SIP framing, caller matching and panel discovery."""
import importlib.util
from pathlib import Path
import sys
import unittest

base = Path(__file__).resolve().parents[1] / "custom_components/came_connect"


def load(name):
    spec = importlib.util.spec_from_file_location("test_" + name, base / (name + ".py"))
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


call = load("bpt_call")
panel = load("bpt_panels")


class TestCalls(unittest.TestCase):
    panels = panel.parse_panels("Outer | 100 | 0000000A\nInner | 100 | 0000000B")

    def test_shared_target_is_ambiguous(self):
        result = call.caller_details("INVITE sip:x SIP/2.0\r\nFrom: <sip:100@example.test>", self.panels)
        self.assertIsNone(result["entrance"])

    def test_panel_hint(self):
        result = call.caller_details("INVITE sip:x SIP/2.0\r\nFrom: <sip:100@example.test>\r\nSubject: 0000000B", self.panels)
        self.assertEqual(result["entrance"], "Inner")

    def test_conflicting_hints(self):
        result = call.caller_details("INVITE sip:x SIP/2.0\r\nFrom: 0000000A <sip:100@example.test>\r\nSubject: Inner", self.panels)
        self.assertIsNone(result["entrance"])

    def test_fragmented_frames(self):
        first = b"INVITE sip:x SIP/2.0\r\nContent-Length: 3\r\n\r\nabc"
        second = b"CANCEL sip:x SIP/2.0\r\nl: 0\r\n\r\n"
        frames, remainder = call.sip_frames(first[:-1])
        self.assertEqual(frames, [])
        frames, remainder = call.sip_frames(remainder + first[-1:] + second)
        self.assertEqual(len(frames), 2)
        self.assertEqual(remainder, b"")

    def test_discovery(self):
        device = {"Modules": [None, {"ModuleId": 1, "Name": "Outer",
            "Settings": [{"SettingId": 3, "Value": "100"}, {"SettingId": 4, "Value": "0000000a"}]}]}
        self.assertEqual(panel.discover_panels(device), self.panels[:1])


if __name__ == "__main__":
    unittest.main()
