"""Record FreeCAD-captured fixtures into tests/apex/fixtures/freecad (needs FreeCAD).

    uv run python tools/record_freecad_fixtures.py

Writes:
  exercises.json      each rectangle-with-hole construction rebuilt in FreeCAD and captured back
                      through the plugin's adapter, keyed by hole mode
  session_trace.jsonl the plugin's messages for a scripted editing session (construction,
                      resize, undo, redo, second document with a same-named sketch, edit exit)
  manifest.json       host version, schema and generator, so fixtures can be re-recorded
"""
import json
import sys
from datetime import date
from pathlib import Path

from apex.brain.contracts import SNAPSHOT_SCHEMA
from apex.brain.sketches import HOLE_MODES, rect_with_hole
from apex.hosts.freecad.runner import run_job

OUT = Path(__file__).resolve().parents[1] / "tests" / "apex" / "fixtures" / "freecad"


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    modes = list(HOLE_MODES)
    built = [rect_with_hole(hole_mode=m).to_dict() for m in modes]
    captured = run_job({"job": "capture", "snapshots": built})
    if "captures" not in captured:
        print("capture failed: %s" % captured.get("reason"), file=sys.stderr)
        return 1
    exercises = {}
    for mode, item in zip(modes, captured["captures"]):
        if not item["ok"]:
            print("%s: %s" % (mode, item["reason"]), file=sys.stderr)
            return 1
        snap = item["snapshot"]
        snap["captured_ns"] = 0
        exercises[mode] = snap
    (OUT / "exercises.json").write_text(json.dumps(exercises, indent=1, sort_keys=True) + "\n")

    trace = run_job({"job": "trace"})
    if not trace.get("ok"):
        print("trace failed: %s" % trace.get("reason"), file=sys.stderr)
        return 1
    with open(OUT / "session_trace.jsonl", "w") as f:
        for message in trace["messages"]:
            if message.get("op") == "snapshot":
                message["snapshot"]["captured_ns"] = 0
            f.write(json.dumps(message, sort_keys=True) + "\n")

    manifest = {"schema": SNAPSHOT_SCHEMA, "host": "FreeCAD", "host_version": captured["host_version"],
                "recorded": date.today().isoformat(), "generator": "tools/record_freecad_fixtures.py",
                "exercises": modes, "trace_steps": [s["step"] for s in trace["log"]]}
    (OUT / "manifest.json").write_text(json.dumps(manifest, indent=1) + "\n")
    print("wrote %d exercises and %d trace messages to %s (FreeCAD %s)"
          % (len(exercises), len(trace["messages"]), OUT, captured["host_version"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
