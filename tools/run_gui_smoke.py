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
import threading
from pathlib import Path

from apex.app import ApexApp
from apex.brain.intent.learned import LearnedInferrer
from apex.brain.replay import read, replay
from apex.hosts.freecad.runner import find_freecadcmd

ROOT = Path(__file__).resolve().parents[1]
PLAN = json.dumps({"title": "Plate with a hole", "steps": [
    {"instruction": "Create a sketch", "tool": "Sketcher_NewSketch"},
    {"instruction": "Draw a rectangle", "tool": "Sketcher_CreateRectangle"}]})


class ScriptedChat:
    """Stands in for the model service so the smoke test is offline and deterministic."""

    def __init__(self):
        self.prompts = []

    def complete(self, messages):
        self.prompts.append(messages[-1]["content"])
        return PLAN


# What the guide's prompt must contain: the document opened before the plugin connected, the
# sketch being edited, and changes recorded after connecting.
CAD_CONTEXT = ("Existing (1 object, never saved)", "already had work open", "Editing Sketch in document SmokePart",
               "- opened document SmokePart", "- opened Sketch for editing", "Sketch: geometry 0 -> 5",
               "Starting point: the user already has a model in SmokePart")


def check_cad_context(prompts):
    if not prompts:
        print("guide CAD context: no prompt was sent")
        return False
    missing = [c for c in CAD_CONTEXT if c not in prompts[0]]
    print("guide CAD context: %s" % ("all %d checks present" % len(CAD_CONTEXT) if not missing
                                     else "MISSING %s\n--- prompt ---\n%s" % (missing, prompts[0])))
    return not missing


def mirror_dashboard_jump(app):
    """Once the dock's question has a plan, jump to step 2 through the dashboard's API."""
    from apex.guide.api import GuideAPI
    api = GuideAPI(app.guide)
    done = []

    def on_chat(state):
        active = state.get("active")
        if active and active["index"] == 0 and not done:
            done.append(True)
            threading.Timer(1.0, lambda: api.send({"action": "goto", "index": 1})).start()
    api.subscribe(on_chat)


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
    ap.add_argument("--shots", help="save pictures of the APEX dock into this folder")
    args = ap.parse_args()
    cmd = gui_command()
    if not cmd:
        print("FreeCAD GUI not found (set APEX_FREECAD)", file=sys.stderr)
        return 2
    with tempfile.TemporaryDirectory(prefix="apex-smoke-") as tmp:
        port = free_port()
        recording = os.path.join(tmp, "recording.jsonl")
        chat = ScriptedChat()
        app = ApexApp(port=port, record=recording, inferrer=LearnedInferrer.load(), chat=chat)
        mirror_dashboard_jump(app)
        edits = []   # opening/closing a sketch arrives as command_start/command_end (guide steps wait on it)
        app.pipeline.add_event_listener(
            lambda e: edits.append(e.event_type) if e.entity_type == "sketch" and e.event_type.startswith("command_") else None)
        app.start()
        env = dict(os.environ, FREECAD_USER_HOME=os.path.join(tmp, "home"), CANGI_AUTOSTART="0",
                   APEX_SMOKE_PORT=str(port), APEX_PLUGIN_PATH=str(ROOT / "plugins" / "freecad" / "Cangi"),
                   APEX_SMOKE_REPORT=os.path.join(tmp, "report.json"),
                   APEX_LOG_DIR=os.path.join(tmp, "logs"))   # never the user's log folder
        if args.shots:
            env["APEX_SMOKE_SHOTS"] = str(Path(args.shots).resolve())
        if not args.show:
            env["QT_QPA_PLATFORM"] = "offscreen"
        output = ""
        try:
            try:
                proc = subprocess.run(cmd + [str(ROOT / "tools" / "freecad" / "gui_smoke.py")], env=env,
                                      capture_output=True, text=True, errors="replace", timeout=180)
                output = proc.stdout + proc.stderr
            except subprocess.TimeoutExpired:
                print("FreeCAD did not exit in time and was stopped", file=sys.stderr)
        finally:
            app.stop()
        report_path = Path(env["APEX_SMOKE_REPORT"])
        if not report_path.exists():
            print("FreeCAD wrote no smoke report. Its output:\n" + output[-4000:], file=sys.stderr)
            plugin_log = Path(env["APEX_LOG_DIR"]) / "freecad-plugin.log"
            if plugin_log.exists():
                print("Plugin log:\n" + plugin_log.read_text()[-4000:], file=sys.stderr)
            print("SMOKE TEST FAILED")
            return 1
        report = json.loads(report_path.read_text())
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
        context_ok = check_cad_context(chat.prompts)
        edits_ok = "command_start" in edits and "command_end" in edits
        live = app.guide.catalogs.get("freecad", {})
        base = app.guide.base_catalogs.get("freecad", {})
        commands_ok = live is not base and live.get("PartDesign_Body") == "New Body" and "Sketcher_CreateTriangle" in live
        print("live command list: %s (%d tools, base %d; not in this FreeCAD: %s; added: %s)" % (
            "ok" if commands_ok else "MISSING", len(live), len(base), ", ".join(sorted(set(base) - set(live))) or "none",
            ", ".join(sorted(set(live) - set(base))) or "none"))
        print("sketch open/close events: %s (%s)" % ("ok" if edits_ok else "MISSING", ", ".join(edits) or "none"))
        ok = report["ok"] and rep["match"] and context_ok and edits_ok and commands_ok
        print("SMOKE TEST %s" % ("PASSED" if ok else "FAILED"))
        return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
