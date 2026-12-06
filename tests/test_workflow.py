"""Behavior checks that do not require FFmpeg."""
import copy
import importlib.util
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEMO = ROOT / "examples" / "door-switch"
spec = importlib.util.spec_from_file_location("door_demo", DEMO / "render.py")
demo = importlib.util.module_from_spec(spec)
spec.loader.exec_module(demo)
from check_plan import check_plan, load_plan  # noqa: E402


class WorkflowTest(unittest.TestCase):
    def setUp(self):
        self.plan = load_plan(DEMO / "plan.json")

    def test_reject_gap_and_overlap(self):
        for invalid in (35, 37):
            plan = copy.deepcopy(self.plan)
            plan["shots"][1]["start"] = invalid
            with self.assertRaisesRegex(ValueError, "gap or overlap"):
                check_plan(plan)

    def test_reject_cue_on_excluded_end_frame(self):
        self.plan["shots"][1]["beats"][-1]["frame"] = 72
        with self.assertRaisesRegex(ValueError, "outside"):
            check_plan(self.plan)

    def test_locked_voiced_cut_needs_real_timing(self):
        self.plan["status"] = "locked"
        self.plan["audio"] = {"mode": "voiced", "timing_source": "estimated"}
        with self.assertRaisesRegex(ValueError, "locked voiced"):
            check_plan(self.plan)

    def test_random_seek_and_state_changes(self):
        contact = demo.draw_frame(58, self.plan).ppm()
        demo.draw_frame(112, self.plan)
        demo.draw_frame(0, self.plan)
        self.assertEqual(contact, demo.draw_frame(58, self.plan).ppm())
        self.assertNotEqual(contact, demo.draw_frame(60, self.plan).ppm())
        self.assertNotEqual(demo.draw_frame(71, self.plan).ppm(), demo.draw_frame(72, self.plan).ppm())


if __name__ == "__main__":
    unittest.main()
