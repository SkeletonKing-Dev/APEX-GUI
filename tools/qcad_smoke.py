"""Run the QCAD plugin in a real QCAD (offscreen) against a stand-in APEX and check what it does.

    uv run python tools/qcad_smoke.py [path/to/qcad]

The stand-in listens on a free port, QCAD loads plugins/qcad/telemetry.js, draws a line, asks a question
in the APEX dock and reports what the dock shows. Checked: the command list and the drawing state reach
APEX, the new line arrives as an entityCreated event, the question arrives as a guide message, and the
dock shows the plan, the current step and its tool. Exit code 0 when everything passed. tests/apex/
test_qcad_plugin.py runs this when QCAD is installed.
"""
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
later(6500, function () {
    qDebug("APEXDOCK " + JSON.stringify({ chat: String(find("ApexChat").plainText), step: String(find("ApexStep").text),
                                          next: find("ApexNext").enabled }));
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
    {"id": "guide:chat", "kind": "chat", "priority": 0, "lifetime_s": 1e9, "payload": CHAT}]}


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


def run(qcad):
    server = socket.socket()
    server.bind(("127.0.0.1", 0))
    server.listen(1)
    server.settimeout(TIMEOUT_S)
    received = []
    threading.Thread(target=serve, args=(server, received), daemon=True).start()
    with tempfile.TemporaryDirectory() as tmp:
        driver = Path(tmp) / "driver.js"
        driver.write_text(DRIVER % {"plugin": PLUGIN.as_posix()})
        env = dict(os.environ, QT_QPA_PLATFORM="offscreen", CANGI_PORT=str(server.getsockname()[1]),
                   APEX_LOG_DIR=tmp)
        proc = subprocess.run([qcad, "-allow-multiple-instances", "-exec", str(driver)], env=env,
                              capture_output=True, text=True, timeout=TIMEOUT_S)
    server.close()
    dock = None
    for line in (proc.stdout + proc.stderr).splitlines():
        if "APEXDOCK " in line:
            dock = json.loads(line.split("APEXDOCK ", 1)[1])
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
    if not dock:
        failed.append("dock report")
    else:
        if "Plate outline" not in dock["chat"] or "Start Rectangle with Size" not in dock["chat"]:
            failed.append("plan in the dock's chat")
        if "Step 1/2" not in dock["step"] or "Tool: Rectangle with Size (type rs)" not in dock["step"]:
            failed.append("current step with its tool in the dock")
        if not dock["next"]:
            failed.append("Next enabled during a plan")
    return failed


def main(argv):
    qcad = argv[1] if len(argv) > 1 else shutil.which("qcad")
    if not qcad:
        print("QCAD not found: pass its path or put qcad on PATH")
        return 2
    received, dock, output = run(qcad)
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
