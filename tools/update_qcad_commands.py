"""Regenerate the guide's QCAD command list from a real QCAD (needs QCAD; runs it offscreen).

    uv run python tools/update_qcad_commands.py [path/to/qcad]

Starts QCAD with the offscreen Qt platform, reads every tool action (RGuiAction) with QCAD's own label,
status tip, menu path, the CAD toolbar panel and toolbar it sits on, and its command-line aliases, and
writes src/apex/guide/data/qcad_commands.json. The id is the action's script class (Line2P is "Line
from 2 Points"): the QCAD plugin highlights the buttons of that action, and its live command list uses
the same ids.
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "src" / "apex" / "guide" / "data" / "qcad_commands.json"
TIP_CHARS = 110
# Script folders whose actions are not drafting tools (developer tools, window arrangement, help).
SKIP_GROUPS = ("Misc/Development", "Misc/MiscDevelopment", "Misc/Examples", "Misc/Tutorials", "Misc/Debugging",
               "Window", "Help", "Widgets", "Reset")

DUMP = r"""
function clean(text) {
    return String(text || "").split("\t")[0].replace(/&/g, "").replace(/\s*\[[^\]]*\]$/, "")
        .replace(/(\.\.\.|\u2026)$/, "").trim();
}
var actions = RGuiAction.getActions();
for (var i = 0; i < actions.length; i++) {
    var a = actions[i];
    try {
        var cls = String(a.getScriptClass() || "");
        var file = String(a.getScriptFile() || "");
        if (!cls || !file || /ToolsPanelAction$|MenuAction$/.test(String(a.objectName))) continue;
        var menu = [];
        var widgets = a.associatedWidgets();
        for (var k = 0; k < widgets.length; k++) {
            if (String(widgets[k].toString()).indexOf("QMenu") !== 0) continue;
            var m = widgets[k];
            while (!isNull(m) && String(m.toString()).indexOf("QMenu") === 0) {
                if (m.title) menu.unshift(clean(m.title));
                m = m.parentWidget();
            }
            break;
        }
        var commands = [];
        try { commands = a.getCommands(); } catch (e) {}
        qDebug("APEXCMD " + JSON.stringify({
            id: cls, label: clean(a.text), tip: String(a.statusTip || ""), file: file,
            widgets: a.getWidgetNames(), menu: menu, commands: commands,
            shortcut: String(a.shortcut.toString())
        }));
    } catch (e) { qDebug("APEXERR " + e); }
}
qDebug("APEXVERSION " + RSettings.getVersionString());
QCoreApplication.exit(0);
"""


def short_tip(tip: str) -> str:
    tip = " ".join(tip.split())
    first = tip.split(". ")[0].rstrip(".")
    return first if len(first) <= TIP_CHARS else first[:TIP_CHARS - 1].rstrip() + "…"


def group_of(script_file: str) -> str:
    """scripts/Draw/Line/Line2P/Line2P.js -> Draw/Line"""
    parts = script_file.replace("\\", "/").split("/")
    if "scripts" in parts:
        parts = parts[parts.index("scripts") + 1:]
    return "/".join(parts[:-2]) if len(parts) > 2 else (parts[0] if parts else "")


def widget(names, suffix: str) -> str:
    """The first widget name with this suffix, without QCAD's "!" (hidden by default) marker."""
    for name in names:
        name = name.lstrip("!")
        if name.endswith(suffix) and not name.startswith("UserToolBar"):
            return name
    return ""


def entry(raw: dict) -> dict:
    names = list(raw.get("widgets") or [])
    panel = widget(names, "ToolsPanel")
    toolbar = widget(names, "ToolBar")
    return {
        "label": raw["label"],
        "tip": short_tip(raw.get("tip") or ""),
        "group": group_of(raw.get("file") or ""),
        "menu": " > ".join(raw.get("menu") or []),
        "panel": panel[:-len("ToolsPanel")] if panel else "",
        "toolbar": toolbar[:-len("ToolBar")] if toolbar else "",
        "commands": [str(c) for c in raw.get("commands") or []][:4],
        "shortcut": raw.get("shortcut") or "",
    }


def main(argv) -> int:
    qcad = argv[1] if len(argv) > 1 else shutil.which("qcad")
    if not qcad:
        sys.exit("QCAD not found: pass its path")
    with tempfile.TemporaryDirectory(prefix="apex-qcad-") as tmp:
        script = Path(tmp) / "dump.js"
        script.write_text(DUMP, encoding="utf-8")
        env = dict(os.environ, QT_QPA_PLATFORM="offscreen", HOME=tmp)   # throwaway QCAD settings
        result = subprocess.run([qcad, "-allow-multiple-instances", "-exec", str(script)], env=env,
                                capture_output=True, text=True, timeout=180)
    lines = (result.stdout + result.stderr).splitlines()
    commands, version = {}, ""
    for line in lines:
        if "APEXCMD " in line:
            raw = json.loads(line.split("APEXCMD ", 1)[1])
            item = entry(raw)
            if item["label"] and not item["group"].startswith(SKIP_GROUPS):
                commands.setdefault(raw["id"], item)
        elif "APEXVERSION " in line:
            version = line.split("APEXVERSION ", 1)[1].strip()
        elif "APEXERR " in line:
            print("warning:", line.split("APEXERR ", 1)[1], file=sys.stderr)
    if not commands:
        sys.exit("no commands read from QCAD:\n" + "\n".join(lines[-20:]))
    data = {"qcad": version, "generator": "tools/update_qcad_commands.py",
            "commands": dict(sorted(commands.items()))}
    OUT.write_text(json.dumps(data, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    groups = sorted({c["group"].split("/")[0] for c in commands.values()})
    print("%d QCAD %s commands -> %s (%s)" % (len(commands), version, OUT.relative_to(ROOT), ", ".join(groups)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
