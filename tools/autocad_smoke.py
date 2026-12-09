"""Run the AutoCAD plugin in a real AutoCAD against a stand-in APEX and check what it does (Windows).

    uv run python tools/autocad_smoke.py [path\\to\\acad.exe] [--dll path\\to\\Cangi.AutoCad.dll]

Builds the plugin when no DLL is given (dotnet build in plugins/autocad), starts a stand-in APEX on a free
port, and starts AutoCAD with a new metric drawing and a script that NETLOADs the plugin, draws a line,
asks a question through the APEX dock (APEXASK), logs what the dock shows (APEXDOCKSTATE), presses Clear
(APEXGUIDE) and logs the dock again, then saves the drawing to a temporary folder and quits. Checked: the
ribbon's command list and the drawing state reach APEX, the new line arrives as an ObjectAppended event
and in the next state with its length, the question arrives as a guide message, and the dock shows the
plan, the current step and where to find its tool, with Next enabled; after Clear the step is gone. Exit
code 0 when everything passed. Also checked: the step's ribbon button is highlighted, the area is circled
in the drawing, and Clear takes both away again; Hold to Ask (APEXVOICE Start, then Send) sends a stand-in
recorder's second of silence as ask_audio.

AutoCAD opens a visible window for about a minute; do not type in it while the script runs. SECURELOAD is
set to 0 only while the plugin is loaded (so AutoCAD does not ask whether to trust the DLL) and set back
right after. Needs AutoCAD 2025 or later and the .NET 8 SDK to build the plugin.
"""
import argparse
import base64
import glob
import json
import os
import socket
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PROJECT = ROOT / "plugins" / "autocad"
TIMEOUT_S = 300            # AutoCAD's start-up alone can take a minute
QUESTION = "draw an 80 by 50 plate"

SCRIPT = """(setq apex-secureload (getvar "SECURELOAD"))
(setvar "SECURELOAD" 0)
(command "_.NETLOAD" "%(dll)s")
(setvar "SECURELOAD" apex-secureload)
_.DELAY 4000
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
_.DELAY 1000
(command "_.SAVEAS" "" "%(save)s")
_.QUIT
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
# The microphone recorder's stand-in: one second of silence, then it waits until it is stopped.
FAKE_RECORDER = "import sys, time\nsys.stdout.buffer.write(bytes(32000))\nsys.stdout.buffer.flush()\ntime.sleep(60)\n"


def fake_recorder(tmp):
    """APEX_RECORDER for the plugin: a .cmd that runs the stand-in with this Python."""
    script = tmp / "fake_record.py"
    script.write_text(FAKE_RECORDER, encoding="ascii")
    cmd = tmp / "fake_record.cmd"
    cmd.write_text('@"%s" "%s"\r\n' % (sys.executable, script), encoding="ascii")
    return {"APEX_RECORDER": str(cmd)}


def serve(server, received, done):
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
                return
            if not data:
                return
            buf += data
            while b"\n" in buf:
                line, buf = buf.split(b"\n", 1)
                msg = json.loads(line)
                received.append(msg)
                if msg.get("op") == "guide" and msg.get("action") == "ask":
                    conn.sendall((json.dumps(FRAME) + "\n").encode())
                elif msg.get("op") == "guide" and msg.get("action") == "clear":
                    conn.sendall((json.dumps(CLEARED) + "\n").encode())
                elif msg.get("op") == "log" and str(msg.get("message", "")).startswith("dock "):
                    if len(docks(received)) >= 2:
                        done.set()


def docks(received):
    return [json.loads(m["message"][len("dock "):]) for m in received
            if m.get("op") == "log" and str(m.get("message", "")).startswith("dock ")]


def find_acad():
    found = sorted(glob.glob(r"C:\Program Files\Autodesk\AutoCAD 20*\acad.exe"))
    return found[-1] if found else None


def build_plugin(acad):
    """dotnet build against the AutoCAD that will run it; returns the DLL."""
    cmd = ["dotnet", "build", str(PROJECT / "Cangi.AutoCad.csproj"), "-c", "Release",
           "-p:AutoCadDir=" + str(Path(acad).parent)]
    subprocess.run(cmd, check=True)
    dll = PROJECT / "bin" / "Release" / "net8.0-windows" / "Cangi.AutoCad.dll"
    if not dll.is_file():
        raise SystemExit("build did not produce " + str(dll))
    return dll


def run(acad, dll):
    server = socket.socket()
    server.bind(("127.0.0.1", 0))
    server.listen(1)
    received, done = [], threading.Event()
    threading.Thread(target=serve, args=(server, received, done), daemon=True).start()
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        script = Path(tmp) / "apex-smoke.scr"
        script.write_text(SCRIPT % {"dll": Path(dll).as_posix(), "question": QUESTION,
                                    "save": (Path(tmp) / "apex-smoke.dwg").as_posix()}, encoding="ascii")
        env = dict(os.environ, CANGI_PORT=str(server.getsockname()[1]), APEX_LOG_DIR=tmp, **fake_recorder(Path(tmp)))
        proc = subprocess.Popen([acad, "/nologo", "/t", "acadiso", "/b", str(script)], env=env)
        finished = done.wait(TIMEOUT_S)
        try:
            proc.wait(60 if finished else 1)
        except subprocess.TimeoutExpired:
            proc.kill()
        log = Path(tmp) / "autocad-plugin.log"
        output = log.read_text(encoding="utf-8", errors="replace") if log.is_file() else "(no plugin log)"
    server.close()
    return received, output


def check(received):
    """Failed checks as text (empty when all passed)."""
    failed = []
    commands = next((m for m in received if m.get("op") == "cad_commands"), None)
    if not commands or "LINE" not in commands.get("labels", {}) or "RECTANG" not in commands.get("toolbar", {}):
        failed.append("cad_commands from the ribbon with LINE and RECTANG")
    states = [m for m in received if m.get("op") == "cad_state"]
    if not states or states[0].get("reason") != "connect" or not states[0]["state"].get("documents"):
        failed.append("cad_state on connect with the open drawing")
    elif not any(o["type"] == "line" and o["props"].get("length") == 80
                 for m in states for d in m["state"]["documents"] for o in d["objects"]):
        failed.append("cad_state with the drawn 80 long line")
    if not any(m.get("kind") == "ObjectAppended" and m.get("type") == "line" for m in received):
        failed.append("ObjectAppended event for the line")
    if not any(m.get("kind") == "CommandWillStart" and m.get("id") == "LINE" for m in received):
        failed.append("CommandWillStart event for LINE")
    if not any(m.get("op") == "guide" and m.get("action") == "ask" and m.get("text") == QUESTION for m in received):
        failed.append("guide ask from the dock")
    audio = next((m["audio"] for m in received if m.get("op") == "guide" and m.get("action") == "ask_audio"), None)
    if audio is None or len(base64.b64decode(audio)) < 16000:
        failed.append("ask_audio with the recording from Hold to Ask")
    shown = docks(received)
    if len(shown) < 2:
        failed.append("dock reports (APEXDOCKSTATE)")
        return failed
    dock, cleared = shown[0], shown[1]
    if not dock["visible"]:
        failed.append("dock visible")
    if "Plate outline" not in dock["chat"] or "Start Rectangle (type REC)." not in dock["chat"]:
        failed.append("plan in the dock's chat")
    if "Step 1/2" not in dock["step"] or "Home tab > Draw panel" not in dock["step"] or "type REC" not in dock["step"]:
        failed.append("current step with where to find its tool in the dock")
    if not dock["next_enabled"] or not dock["ask_enabled"]:
        failed.append("Next and Ask enabled during a plan")
    if not any("Home > Draw" in h for h in dock.get("highlighted", [])):
        failed.append("Rectangle button highlighted on the ribbon (Home > Draw)")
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
    parser.add_argument("acad", nargs="?", help="acad.exe (default: the newest AutoCAD in Program Files)")
    parser.add_argument("--dll", help="Cangi.AutoCad.dll to load (default: build plugins/autocad)")
    args = parser.parse_args(argv)
    if sys.platform != "win32":
        print("AutoCAD runs on Windows only")
        return 2
    acad = args.acad or find_acad()
    if not acad or not Path(acad).is_file():
        print("AutoCAD not found: pass the path to acad.exe")
        return 2
    dll = Path(args.dll) if args.dll else build_plugin(acad)
    started = time.time()
    received, output = run(acad, dll)
    failed = check(received)
    for name in failed:
        print("FAILED:", name)
    if failed:
        print("--- plugin log (tail) ---\n" + "\n".join(output.splitlines()[-30:]))
        print("--- received ---\n" + "\n".join(json.dumps(m)[:200] for m in received))
        return 1
    print("AutoCAD plugin OK: %d messages in %.0f s, dock shows the plan and step" % (len(received), time.time() - started))
    return 0


if __name__ == "__main__":
    sys.exit(main())
