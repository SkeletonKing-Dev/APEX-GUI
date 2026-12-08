"""Run the AutoCAD for Mac plugin in a real AutoCAD 2027 for Mac against a stand-in APEX and check what it does.

    uv run python tools/autocad_mac_smoke.py [--bundle path/to/ApexAutoCAD.bundle] [--port 8765] [--launch]

The macOS twin of tools/autocad_smoke.py. Builds the plugin when no bundle is given
(plugins/autocad-mac/build.sh), copies it to a temporary folder next to a stand-in microphone recorder
(apex-record: one second of silence), starts a stand-in APEX on 127.0.0.1:PORT and writes a script that
loads the plugin, draws a line, asks a question through the APEX palette (APEXASK), logs what the palette
shows (APEXDOCKSTATE), uses Hold to Ask (APEXVOICE Start, then Send), presses Clear (APEXGUIDE) and logs the
palette again. AutoCAD for Mac has no start-up script switch, so the tool prints the line to type at
AutoCAD's command line (a SCRIPT call with the script's path); --launch opens AutoCAD 2027 first.

Checked, as on Windows: the Tool Sets and menu commands and the drawing state reach APEX, the new line
arrives as an ObjectAppended event and in the next state with its length, the question arrives as a guide
message, the palette shows the plan, the current step and where to find its tool on the Mac (Tool Sets >
Drafting > Draw, the Draw menu, or type REC), with Next enabled; the step's command is highlighted, the area
is circled in the drawing, Hold to Ask sends the recording as ask_audio, and Clear takes the step, the
highlight and the markers away. Exit code 0 when everything passed.

Do not type in AutoCAD while the script runs (about 20 s). The plugin is loaded the normal way: if AutoCAD
asks whether to load it, answer that prompt yourself. The drawing is left open and unsaved.
"""
import argparse
import base64
import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PROJECT = ROOT / "plugins" / "autocad-mac"
APP = Path("/Applications/Autodesk/AutoCAD 2027/AutoCAD 2027.app")
TIMEOUT_S = 600            # time to type the SCRIPT line and for AutoCAD to run it
QUESTION = "draw an 80 by 50 plate"

# An APEX plugin loaded before (an earlier run) is unloaded first, so its commands do not stay in the way.
SCRIPT = """(foreach a (arx) (if (wcmatch (strcase a) "*APEXAUTOCAD*") (arxunload a nil)))
(arxload "%(bundle)s")
_.DELAY 3000
_.LINE 0,0 80,0

_.DELAY 2500
APEXASK
%(question)s
_.DELAY 3000
APEXDOCKSTATE
APEXVOICE
Start
_.DELAY 1500
APEXVOICE
Send
_.DELAY 1500
APEXGUIDE
Clear
_.DELAY 2500
APEXDOCKSTATE
"""

CHAT = {"enabled": True, "backend": "test", "level": "basic", "status": {"state": "idle", "text": ""},
        "turns": [{"id": 1, "role": "user", "text": QUESTION, "platform": "autocad", "origin": "autocad"},
                  {"id": 2, "role": "assistant", "kind": "plan", "title": "Plate outline", "sources": [],
                   "steps": [{"instruction": "Start Rectangle (type REC)."},
                             {"instruction": "Type 0,0 and press Enter, then @80,50 and Enter."}]}],
        "active": {"turn": 2, "index": 0, "total": 2, "title": "Plate outline", "platform": "autocad"}}
FRAME = {"op": "overlay", "seq": 1, "status": {"state": "idle", "text": ""}, "steps": [
    {"id": "guide:panel", "kind": "panel", "priority": 3, "lifetime_s": 1e9,
     "payload": {"lines": ["Step 1/2", "Start Rectangle (type REC)."]}},
    {"id": "guide:tool", "kind": "highlight", "priority": 5, "lifetime_s": 1e9,
     "payload": {"tool": "RECTANG", "subtle": False}},
    {"id": "guide:region", "kind": "region", "priority": 8, "lifetime_s": 1e9,
     "payload": {"space": "world", "center": [40, 25, 0], "radius": 30, "text": "plate goes here"}},
    {"id": "guide:chat", "kind": "chat", "priority": 0, "lifetime_s": 1e9, "payload": CHAT}]}
CLEARED = {"op": "overlay", "seq": 2, "status": {"state": "idle", "text": ""}, "steps": []}
# The microphone recorder's stand-in: one second of silence (16 kHz mono 16-bit), then it waits to be stopped.
FAKE_RECORDER = "#!/bin/sh\nhead -c 32000 /dev/zero\nexec sleep 60\n"


def serve(server, received, done):
    """The stand-in APEX: answers the question with FRAME and Clear with CLEARED. Accepts reconnects."""
    while not done.is_set():
        try:
            conn, _ = server.accept()
        except OSError:
            return
        buf = b""
        with conn:
            while True:
                try:
                    data = conn.recv(65536)
                except OSError:
                    break
                if not data:
                    break
                buf += data
                while b"\n" in buf:
                    line, buf = buf.split(b"\n", 1)
                    msg = json.loads(line)
                    received.append(msg)
                    if msg.get("op") == "guide" and msg.get("action") == "ask":
                        conn.sendall((json.dumps(FRAME) + "\n").encode())
                    elif msg.get("op") == "guide" and msg.get("action") == "clear":
                        conn.sendall((json.dumps(CLEARED) + "\n").encode())
                    if len(docks(received)) >= 2 and audio_of(received) is not None:
                        done.set()


def docks(received):
    return [json.loads(m["message"][len("dock "):]) for m in received
            if m.get("op") == "log" and str(m.get("message", "")).startswith("dock ")]


def audio_of(received):
    return next((m["audio"] for m in received if m.get("op") == "guide" and m.get("action") == "ask_audio"), None)


def build_plugin():
    """build.sh against the installed AutoCAD; returns the bundle."""
    subprocess.run(["bash", str(PROJECT / "build.sh")], check=True)
    bundle = PROJECT / "build" / "ApexAutoCAD.bundle"
    if not (bundle / "Contents" / "MacOS" / "ApexAutoCAD").is_file():
        raise SystemExit("build did not produce " + str(bundle))
    return bundle


def prepare(tmp, bundle, port):
    """The bundle and the stand-in recorder side by side in tmp, and the script; returns the script."""
    target = tmp / "ApexAutoCAD.bundle"
    shutil.copytree(bundle, target, symlinks=True)
    recorder = tmp / "apex-record"
    recorder.write_text(FAKE_RECORDER, encoding="ascii")
    recorder.chmod(0o755)
    script = tmp / "apex-smoke.scr"
    script.write_text(SCRIPT % {"bundle": target.as_posix(), "question": QUESTION}, encoding="ascii")
    return script


def autocad_running():
    return subprocess.run(["pgrep", "-x", "AutoCAD"], capture_output=True).returncode == 0


def run(bundle, port=8765, launch=False, timeout=TIMEOUT_S):
    server = socket.socket()
    server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    server.bind(("127.0.0.1", port))
    server.listen(1)
    received, done = [], threading.Event()
    threading.Thread(target=serve, args=(server, received, done), daemon=True).start()
    log_dir = Path(os.environ.get("APEX_LOG_DIR") or Path.home() / "Library" / "Logs" / "APEX-GUI")
    log = log_dir / "autocad-plugin.log"
    start = log.stat().st_size if log.is_file() else 0
    tmp = Path(tempfile.mkdtemp(prefix="apex-smoke-"))
    try:
        script = prepare(tmp, bundle, port)
        if launch and not autocad_running():
            subprocess.run(["open", "-a", str(APP), "--env", "CANGI_PORT=%d" % port], check=True)
        print('In AutoCAD, type at the command line:\n\n    (command "_.SCRIPT" "%s")\n' % script, flush=True)
        done.wait(timeout)
        time.sleep(1)
        output = ""
        if log.is_file():
            with log.open("rb") as f:
                f.seek(start)
                output = f.read().decode("utf-8", errors="replace")
    finally:
        server.close()
        shutil.rmtree(tmp, ignore_errors=True)
    return received, output


def check(received):
    """Failed checks as text (empty when all passed)."""
    failed = []
    commands = next((m for m in received if m.get("op") == "cad_commands"), None)
    if not commands or "LINE" not in commands.get("labels", {}) or "RECTANG" not in commands.get("toolbar", {}):
        failed.append("cad_commands from the Tool Sets and menus with LINE and RECTANG")
    states = [m for m in received if m.get("op") == "cad_state"]
    if not states or states[0].get("reason") != "connect" or not states[0]["state"].get("documents"):
        failed.append("cad_state on connect with the open drawing")
    elif not any(o["type"] == "line" and o["props"].get("length") == 80
                 for m in states for d in m["state"]["documents"] for o in d["objects"]):
        failed.append("cad_state with the drawn 80 long line")
    elif "for Mac" not in states[0]["state"].get("application", ""):
        failed.append("cad_state names AutoCAD for Mac")
    if not any(m.get("kind") == "ObjectAppended" and m.get("type") == "line" for m in received):
        failed.append("ObjectAppended event for the line")
    if not any(m.get("kind") == "CommandWillStart" and m.get("id") == "LINE" for m in received):
        failed.append("CommandWillStart event for LINE")
    if not any(m.get("op") == "guide" and m.get("action") == "ask" and m.get("text") == QUESTION for m in received):
        failed.append("guide ask from the palette")
    audio = audio_of(received)
    if audio is None or len(base64.b64decode(audio)) < 16000:
        failed.append("ask_audio with the recording from Hold to Ask")
    shown = docks(received)
    if len(shown) < 2:
        failed.append("palette reports (APEXDOCKSTATE)")
        return failed
    dock, cleared = shown[0], shown[1]
    if not dock["visible"]:
        failed.append("palette visible")
    if "Plate outline" not in dock["chat"] or "Start Rectangle (type REC)." not in dock["chat"]:
        failed.append("plan in the palette's chat")
    if ("Step 1/2" not in dock["step"] or "Tool Sets > Drafting > Draw" not in dock["step"]
            or "Draw menu > Rectangle" not in dock["step"] or "type REC" not in dock["step"]):
        failed.append("current step with where to find its tool on the Mac in the palette")
    if not dock["next_enabled"] or not dock["ask_enabled"]:
        failed.append("Next and Ask enabled during a plan")
    if not any("Draw" in h for h in dock.get("highlighted", [])):
        failed.append("Rectangle highlighted on the Tool Sets palette or in the Draw menu")
    if not dock.get("voice", {}).get("enabled"):
        failed.append("Hold to Ask enabled (recorder found)")
    if dock.get("markers", 0) < 2:
        failed.append("area circled in the drawing")
    if cleared["step"]:
        failed.append("step removed after Clear")
    if cleared.get("highlighted") or cleared.get("markers"):
        failed.append("highlight and markers removed after Clear")
    return failed


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--bundle", help="ApexAutoCAD.bundle to load (default: build plugins/autocad-mac)")
    parser.add_argument("--port", type=int, default=8765, help="port of the stand-in APEX (default 8765, the plugin's)")
    parser.add_argument("--launch", action="store_true", help="open AutoCAD 2027 first when it is not running")
    parser.add_argument("--timeout", type=int, default=TIMEOUT_S, help="seconds to wait (default %d)" % TIMEOUT_S)
    args = parser.parse_args(argv)
    if sys.platform != "darwin":
        print("AutoCAD for Mac runs on macOS only")
        return 2
    if not args.bundle and not APP.is_dir():
        print("AutoCAD 2027 for Mac not found: " + str(APP))
        return 2
    bundle = Path(args.bundle) if args.bundle else build_plugin()
    started = time.time()
    received, output = run(bundle, args.port, args.launch, args.timeout)
    failed = check(received)
    for name in failed:
        print("FAILED:", name)
    if failed:
        print("--- plugin log (tail) ---\n" + "\n".join(output.splitlines()[-30:]))
        print("--- received ---\n" + "\n".join(json.dumps(m)[:200] for m in received))
        return 1
    print("AutoCAD for Mac plugin OK: %d messages in %.0f s, the palette shows the plan and step"
          % (len(received), time.time() - started))
    return 0


if __name__ == "__main__":
    sys.exit(main())
