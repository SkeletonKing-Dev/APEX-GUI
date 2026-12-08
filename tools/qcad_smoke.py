"""Run the QCAD plugin in a real QCAD (offscreen) against a stand-in APEX and check what it does.

    uv run python tools/qcad_smoke.py [--shot qcad.png] [path/to/qcad]

The stand-in listens on a free port, QCAD loads plugins/qcad/telemetry.js, draws a line, asks a question
in the APEX dock and reports what the dock shows. Checked: the command list and the drawing state reach
APEX, the new line arrives as an entityCreated event, the question arrives as a guide message, and the
dock shows the plan, the current step and where to find its tool, holding Hold to Ask sends the
recording (from a stand-in recorder on PATH) as ask_audio, the tool's buttons are outlined and
the area is circled in the drawing, and Clear takes the highlight away again. With --shot FILE a screenshot
of QCAD showing the step is saved. Exit code 0 when everything passed. tests/apex/
test_qcad_plugin.py runs this when QCAD is installed.
"""
import base64
import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PLUGIN = ROOT / "plugins" / "qcad" / "telemetry.js"
TIMEOUT_S = 90

DRIVER = r"""
include("%(plugin)s");
var appWin = EAction.getMainWindow();
function later(ms, fn) { var t = new QTimer(appWin); t.singleShot = true; t.interval = ms; t.timeout.connect(fn); t.start(); }
function find(name) { return appWin.findChild(name); }
later(2500, function () {
    var di = EAction.getDocumentInterface();
    var op = new RAddObjectsOperation();
    op.addObject(new RLineEntity(di.getDocument(), new RLineData(new RVector(0, 0), new RVector(80, 0))));
    di.applyOperation(op);
});
later(4000, function () {
    find("ApexAsk").text = "draw an 80 by 50 plate";
    find("ApexAskButton").click();
});
later(4300, function () { find("ApexVoice").pressed(); });     // hold to ask...
later(5300, function () { find("ApexVoice").released(); });    // ...and release
function styled(name) { var w = find(name); return !isNull(w) && String(w.styleSheet).indexOf("ffc800") >= 0; }
later(6500, function () {
    if (%(shot)s) appWin.grab().save(%(shot)s);
    qDebug("APEXDOCK " + JSON.stringify({ chat: String(find("ApexChat").plainText), step: String(find("ApexStep").text),
                                          next: find("ApexNext").enabled, group: styled("ShapeToolsPanelButton") }));
    find("ApexClear").click();
});
later(8000, function () {
    qDebug("APEXCLEARED " + JSON.stringify({ group: styled("ShapeToolsPanelButton"), step: find("ApexStep").visible }));
    QCoreApplication.exit(0);
});
"""

CHAT = {"enabled": True, "backend": "test", "level": "basic", "status": {"state": "idle", "text": ""},
        "turns": [{"id": 1, "role": "user", "text": "draw an 80 by 50 plate", "platform": "qcad", "origin": "qcad"},
                  {"id": 2, "role": "assistant", "kind": "plan", "title": "Plate outline", "sources": [],
                   "steps": [{"instruction": "Start Rectangle with Size (type rs)."},
                             {"instruction": "Type 80 and 50 in the Tool Options bar."}]}],
        "active": {"turn": 2, "index": 0, "total": 2, "title": "Plate outline", "platform": "qcad"}}
FRAME = {"op": "overlay", "seq": 1, "status": {"state": "idle", "text": ""}, "steps": [
    {"id": "guide:panel", "kind": "panel", "priority": 3, "lifetime_s": 1e9,
     "payload": {"lines": ["Step 1/2", "Start Rectangle with Size (type rs)."]}},
    {"id": "guide:tool", "kind": "highlight", "priority": 5, "lifetime_s": 1e9,
     "payload": {"tool": "ShapeRectangleSize", "subtle": False}},
    {"id": "guide:region", "kind": "region", "priority": 8, "lifetime_s": 1e9,
     "payload": {"space": "world", "center": [40, 25], "radius": 30, "text": "plate goes here"}},
    {"id": "guide:chat", "kind": "chat", "priority": 0, "lifetime_s": 1e9, "payload": CHAT}]}
CLEARED = {"op": "overlay", "seq": 2, "status": {"state": "idle", "text": ""}, "steps": []}


def serve(server, received):
    conn, _ = server.accept()
    buf = b""
    with conn:
        while True:
            data = conn.recv(65536)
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


FAKE_RECORDER = "#!/bin/sh\nhead -c 32000 /dev/zero\nexec sleep 60\n"   # one second of silence, then waits


def fake_recorder(tmp):
    """PATH with a stand-in parec first: the test does not use the microphone."""
    bin_dir = tmp / "bin"
    bin_dir.mkdir()
    recorder = bin_dir / "parec"
    recorder.write_text(FAKE_RECORDER)
    recorder.chmod(0o755)
    return {"PATH": str(bin_dir) + os.pathsep + os.environ.get("PATH", "")}


def own_settings(tmp):
    """Environment for a QCAD with its own settings folder holding a copy of the user's settings file
    only. A QCAD the user has open autosaves ~Recovered_*.dxf next to its settings, and a second QCAD then
    waits for an answer to "recover these files?", which nobody sees offscreen."""
    config = tmp / "home" / ".config"
    (config / "QCAD").mkdir(parents=True)
    user = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "QCAD" / "QCAD3.conf"
    if user.is_file():
        shutil.copy(user, config / "QCAD" / "QCAD3.conf")
    return {"HOME": str(tmp / "home"), "XDG_CONFIG_HOME": str(config)}


def run(qcad, shot=None):
    server = socket.socket()
    server.bind(("127.0.0.1", 0))
    server.listen(1)
    server.settimeout(TIMEOUT_S)
    received = []
    threading.Thread(target=serve, args=(server, received), daemon=True).start()
    with tempfile.TemporaryDirectory() as tmp:
        driver = Path(tmp) / "driver.js"
        driver.write_text(DRIVER % {"plugin": PLUGIN.as_posix(), "shot": json.dumps(str(shot)) if shot else "null"})
        env = dict(os.environ, QT_QPA_PLATFORM="offscreen", CANGI_PORT=str(server.getsockname()[1]),
                   APEX_LOG_DIR=tmp, **own_settings(Path(tmp)), **fake_recorder(Path(tmp)))
        proc = subprocess.run([qcad, "-allow-multiple-instances", "-exec", str(driver)], env=env,
                              capture_output=True, text=True, timeout=TIMEOUT_S)
    server.close()
    dock = None
    for line in (proc.stdout + proc.stderr).splitlines():
        if "APEXDOCK " in line:
            dock = json.loads(line.split("APEXDOCK ", 1)[1])
        elif "APEXCLEARED " in line and dock is not None:
            dock["cleared"] = json.loads(line.split("APEXCLEARED ", 1)[1])
    return received, dock, proc.stdout + proc.stderr


def check(received, dock):
    """Failed checks as text (empty when all passed)."""
    failed = []
    commands = next((m for m in received if m.get("op") == "cad_commands"), None)
    if not commands or commands["labels"].get("Line2P") != "Line from 2 Points":
        failed.append("cad_commands with Line2P = Line from 2 Points")
    states = [m for m in received if m.get("op") == "cad_state"]
    if not states or states[0].get("reason") != "connect" or not states[0]["state"].get("documents"):
        failed.append("cad_state on connect with the open drawing")
    elif not any(o["type"] == "line" and o["props"].get("length") == 80
                 for m in states for d in m["state"]["documents"] for o in d["objects"]):
        failed.append("cad_state with the drawn 80 long line")
    if not any(m.get("kind") == "entityCreated" and m.get("type") == "line" for m in received):
        failed.append("entityCreated event for the line")
    if not any(m.get("op") == "guide" and m.get("action") == "ask" and m.get("text") == "draw an 80 by 50 plate"
               for m in received):
        failed.append("guide ask from the dock")
    audio = next((m["audio"] for m in received if m.get("op") == "guide" and m.get("action") == "ask_audio"), None)
    if audio is None or len(base64.b64decode(audio)) < 16000:
        failed.append("ask_audio with the recording from Hold to Ask")
    if not dock:
        failed.append("dock report")
    else:
        if "Plate outline" not in dock["chat"] or "Start Rectangle with Size" not in dock["chat"]:
            failed.append("plan in the dock's chat")
        where = "Tool: Rectangle with Size. Where: CAD toolbar (left) &gt; Shape group, or menu Draw &gt; Shape, or type rs"
        if "Step 1/2" not in dock["step"] or where not in dock["step"]:
            failed.append("current step with where to find its tool in the dock")
        if not dock["next"]:
            failed.append("Next enabled during a plan")
        if not dock["group"]:
            failed.append("Shape group button outlined in the CAD toolbar")
        cleared = dock.get("cleared") or {}
        if cleared.get("group") is not False or cleared.get("step") is not False:
            failed.append("highlight and step removed after Clear")
    return failed


def main(argv):
    shot = None
    if "--shot" in argv:
        i = argv.index("--shot")
        shot = Path(argv[i + 1]).resolve()
        argv = argv[:i] + argv[i + 2:]
    qcad = argv[1] if len(argv) > 1 else shutil.which("qcad")
    if not qcad:
        print("QCAD not found: pass its path or put qcad on PATH")
        return 2
    received, dock, output = run(qcad, shot)
    failed = check(received, dock)
    for name in failed:
        print("FAILED:", name)
    if failed:
        print("--- QCAD output (tail) ---\n" + "\n".join(output.splitlines()[-30:]))
        print("--- received ---\n" + "\n".join(json.dumps(m)[:200] for m in received))
        return 1
    print("QCAD plugin OK: %d messages, dock shows the plan and step" % len(received))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
