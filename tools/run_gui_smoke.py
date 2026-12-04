"""Run the FreeCAD GUI smoke test against an in-process brain (needs FreeCAD; no display needed).

    uv run python tools/run_gui_smoke.py [--show]

Uses an isolated FreeCAD user directory, so the developer's own FreeCAD settings and Mod folder
are not touched. Prints the step report and replays the recorded decisions.
"""
import argparse
import json
import os
import socket
import subprocess
import sys
import tempfile
from pathlib import Path

from apex.app import ApexApp
from apex.brain.intent.learned import LearnedInferrer
from apex.brain.replay import read, replay
from apex.hosts.freecad.runner import find_freecadcmd

ROOT = Path(__file__).resolve().parents[1]


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def gui_command():
    cmd = find_freecadcmd()
    if not cmd:
        return None
    if cmd[0].endswith(".AppImage"):
        return [cmd[0], "--appimage-extract-and-run"]
    gui = Path(cmd[0]).with_name("FreeCAD")
    return [str(gui)] if gui.exists() else None


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--show", action="store_true", help="use the real display instead of offscreen")
    args = ap.parse_args()
    cmd = gui_command()
    if not cmd:
        print("FreeCAD GUI not found (set APEX_FREECAD)", file=sys.stderr)
        return 2
    with tempfile.TemporaryDirectory(prefix="apex-smoke-") as tmp:
        port = free_port()
        recording = os.path.join(tmp, "recording.jsonl")
        app = ApexApp(port=port, record=recording, inferrer=LearnedInferrer.load())
        app.start()
        env = dict(os.environ, FREECAD_USER_HOME=os.path.join(tmp, "home"), CANGI_AUTOSTART="0",
                   APEX_SMOKE_PORT=str(port), APEX_PLUGIN_PATH=str(ROOT / "plugins" / "freecad" / "Cangi"),
                   APEX_SMOKE_REPORT=os.path.join(tmp, "report.json"))
        if not args.show:
            env["QT_QPA_PLATFORM"] = "offscreen"
        try:
            subprocess.run(cmd + [str(ROOT / "tools" / "freecad" / "gui_smoke.py")], env=env,
                           capture_output=True, timeout=180)
        finally:
            app.stop()
        report = json.loads(Path(env["APEX_SMOKE_REPORT"]).read_text())
        for step in report["steps"]:
            print("%7.3f %-20s %s" % (step["t"] - report["steps"][0]["t"], step["step"], {k: v for k, v in step.items() if k not in ("step", "t", "dock_text")}))
        if report.get("error"):
            print(report["error"])
        rep = replay(read(recording))
        acks = [a for a in app.brain.render_acks if a.get("publish_to_render_ms") is not None]
        timings = [t["timings_ms"]["receive_to_decision"] for t in app.brain.traces if t["decision"]]
        print("decisions reproducible on replay: %s (%d)" % (rep["match"], len(rep["recorded"])))
        if timings:
            print("receive->decision ms: max %.1f, median %.1f" % (max(timings), sorted(timings)[len(timings) // 2]))
        if acks:
            print("publish->HUD render ms: %s" % ", ".join("%.1f" % a["publish_to_render_ms"] for a in acks))
        print("SMOKE TEST %s" % ("PASSED" if report["ok"] and rep["match"] else "FAILED"))
        return 0 if report["ok"] and rep["match"] else 1


if __name__ == "__main__":
    sys.exit(main())
