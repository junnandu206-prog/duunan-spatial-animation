"""Check a Duunan shot plan's structural and frame-range invariants."""
import argparse
import json
import sys
from pathlib import Path


def require(ok, message):
    if not ok:
        raise ValueError(message)


def integer(value):
    return type(value) is int


def named(obj, key, scope):
    value = obj.get(key)
    require(isinstance(value, str) and value.strip(), f"{scope}.{key} must be non-empty text")
    return value


def check_plan(plan):
    require(isinstance(plan, dict), "plan must be a JSON object")
    require(integer(plan.get("version")) and plan["version"] == 1, "unsupported plan version")
    for key in ("fps", "width", "height", "duration_frames"):
        require(integer(plan.get(key)) and plan[key] > 0, f"{key} must be a positive integer")
    status = plan.get("status")
    require(status in ("draft", "demo", "locked"), "status must be draft, demo, or locked")
    audio = plan.get("audio")
    require(isinstance(audio, dict) and audio.get("mode") in ("none", "voiced"),
            "audio.mode must be none or voiced")
    if status == "locked" and audio["mode"] == "voiced":
        require(audio.get("timing_source") in ("word-timestamps", "manual-audio-review"),
                "locked voiced plans must declare word-timestamps or manual-audio-review")
    shots = plan.get("shots")
    require(isinstance(shots, list) and len(shots) > 0, "shots must be a non-empty array")
    expected_start = 0
    ids = set()
    for index, shot in enumerate(shots):
        scope = f"shots[{index}]"
        require(isinstance(shot, dict), f"{scope} must be an object")
        shot_id = named(shot, "id", scope)
        require(shot_id not in ids, f"duplicate shot id: {shot_id}")
        ids.add(shot_id)
        for key in ("camera", "focus", "state_in", "state_out"):
            named(shot, key, scope)
        start, end = shot.get("start"), shot.get("end")
        require(integer(start) and integer(end), f"{shot_id} start and end must be integer frames")
        require(start == expected_start, f"{shot_id} starts at {start}; expected {expected_start} (gap or overlap)")
        require(start < end <= plan["duration_frames"], f"{shot_id} interval is empty or out of range")
        expected_start = end
        beats = shot.get("beats")
        require(isinstance(beats, list), f"{shot_id}.beats must be an array (possibly empty)")
        previous = start
        names = set()
        for beat in beats:
            require(isinstance(beat, dict), f"{shot_id} beat must be an object")
            name = named(beat, "name", shot_id)
            require(name not in names, f"{shot_id} duplicate beat: {name}")
            names.add(name)
            frame = beat.get("frame")
            require(integer(frame) and start <= frame < end, f"{shot_id}/{name} falls outside [{start},{end})")
            require(frame >= previous, f"{shot_id}/{name} is not in frame order")
            previous = frame
    require(expected_start == plan["duration_frames"], "last shot end does not equal duration_frames")
    return plan


def load_plan(path):
    return check_plan(json.loads(Path(path).read_text(encoding="utf-8-sig")))


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("plan", type=Path)
    args = ap.parse_args()
    try:
        p = load_plan(args.plan)
    except (OSError, ValueError) as exc:
        print(f"Invalid plan: {exc}", file=sys.stderr)
        return 1
    print(f"Plan structure OK: {p['status']}, {len(p['shots'])} shots, "
          f"{p['duration_frames']} frames, {p['duration_frames']/p['fps']:.3f}s, "
          f"{p['width']}x{p['height']} @ {p['fps']} fps.")
    print("Check real sync, rights and the rendered picture separately.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
