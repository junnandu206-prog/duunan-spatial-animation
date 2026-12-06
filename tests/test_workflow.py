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
        for invalid in (53, 55):
            plan = copy.deepcopy(self.plan)
            plan["shots"][1]["start"] = invalid
            with self.assertRaisesRegex(ValueError, "gap or overlap"):
                check_plan(plan)

    def test_reject_cue_on_excluded_end_frame(self):
        self.plan["shots"][1]["beats"][-1]["frame"] = 102
        with self.assertRaisesRegex(ValueError, "outside"):
            check_plan(self.plan)

    def test_locked_voiced_cut_needs_real_timing(self):
        self.plan["status"] = "locked"
        self.plan["audio"] = {"mode": "voiced", "timing_source": "estimated"}
        with self.assertRaisesRegex(ValueError, "locked voiced"):
            check_plan(self.plan)

    def test_random_seek_and_state_changes(self):
        contact = demo.draw_frame(78, self.plan).ppm()
        demo.draw_frame(188, self.plan)
        demo.draw_frame(0, self.plan)
        self.assertEqual(contact, demo.draw_frame(78, self.plan).ppm())
        self.assertNotEqual(contact, demo.draw_frame(82, self.plan).ppm())

    def test_press_and_reveal_are_ordered(self):
        at_contact = demo.state_at(78, self.plan)
        pressing = demo.state_at(82, self.plan)
        self.assertEqual(at_contact[2], demo.SWITCH)
        self.assertEqual(pressing[3], 1)
        self.assertGreater(pressing[2][2], at_contact[2][2])
        self.assertEqual(demo.state_at(140, self.plan)[4], 0)
        self.assertGreater(demo.state_at(150, self.plan)[4], 0)

    def test_sound_slice_matches_full_render(self):
        parent = demo.sound_pcm(75, 89, self.plan)
        clip = demo.sound_pcm(81, 85, self.plan)
        bytes_per_frame = 2 * demo.SAMPLE_RATE // self.plan["fps"]
        self.assertEqual(clip, parent[6*bytes_per_frame:10*bytes_per_frame])
        self.assertNotEqual(clip[:bytes_per_frame], clip[2*bytes_per_frame:3*bytes_per_frame])


if __name__ == "__main__":
    unittest.main()
