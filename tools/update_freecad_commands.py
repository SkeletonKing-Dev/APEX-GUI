"""Regenerate the guide's FreeCAD command list from a real FreeCAD (needs the FreeCAD GUI).

    uv run python tools/update_freecad_commands.py

Starts FreeCAD offscreen with a throwaway user folder, opens every built-in workbench (and a sketch),
reads every toolbar command with FreeCAD's own label, tooltip, toolbar and workbenches, and writes
src/apex/guide/data/freecad_commands.json. The guide picks the tools for each question from this list
(apex.guide.toolsearch), names buttons as FreeCAD does ("New Body"), and can highlight any of them.
"""
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

from apex.hosts.freecad.runner import find_freecadcmd

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "src" / "apex" / "guide" / "data" / "freecad_commands.json"
STD = ("Std_New", "Std_Open", "Std_Save", "Std_ViewFitAll", "Std_ViewIsometric", "Std_ViewFront", "Std_ViewTop",
       "Std_ViewRight", "Std_Measure")
TIP_CHARS = 110


SHARED = 10   # on the toolbars of this many workbenches or more: a general tool


def _owners(workbenches) -> list:
    return ["General"] if len(set(workbenches)) >= SHARED else sorted(set(workbenches))


def short_tip(tip: str) -> str:
    tip = " ".join(tip.split())
    first = tip.split(". ")[0].rstrip(".")
    return first if len(first) <= TIP_CHARS else first[:TIP_CHARS - 1].rstrip() + "…"


def main() -> int:
    cmd = find_freecadcmd()
    if not cmd:
        print("FreeCAD not found (set APEX_FREECAD)", file=sys.stderr)
        return 2
    gui = [cmd[0], "--appimage-extract-and-run"] if cmd[0].endswith(".AppImage") else [
        str(Path(cmd[0]).with_name("FreeCAD"))]
    with tempfile.TemporaryDirectory(prefix="apex-commands-") as tmp:
        raw = Path(tmp) / "commands.json"
        env = dict(os.environ, FREECAD_USER_HOME=str(Path(tmp) / "home"), APEX_COMMANDS_OUT=str(raw),
                   APEX_LOG_DIR=str(Path(tmp) / "logs"), QT_QPA_PLATFORM="offscreen")
        subprocess.run(gui + [str(ROOT / "tools" / "freecad" / "dump_commands.py")], env=env,
                       capture_output=True, timeout=600)
        if not raw.exists():
            print("FreeCAD wrote no command list", file=sys.stderr)
            return 1
        data = json.loads(raw.read_text())
    commands = {}
    for name, c in sorted(data["commands"].items()):
        if "_Comp" in name or (name.startswith("Std_") and name not in STD) or not c["label"]:
            continue
        commands[name] = {"label": c["label"], "tip": short_tip(c["tip"]), "toolbar": c["toolbar"],
                          "group": c["group"], "workbenches": _owners(c["workbenches"])}
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps({"freecad": ".".join(data["freecad"]), "generator": "tools/update_freecad_commands.py",
                               "workbenches": data["workbenches"], "commands": commands},
                              indent=1, ensure_ascii=False) + "\n")
    print("%d commands in %d workbenches from FreeCAD %s -> %s" % (
        len(commands), len(data["workbenches"]), ".".join(data["freecad"]), OUT.relative_to(ROOT)))
    for wb, error in sorted(data.get("failed", {}).items()):
        print("  could not open %s: %s" % (wb, error))
    return 0


if __name__ == "__main__":
    sys.exit(main())
