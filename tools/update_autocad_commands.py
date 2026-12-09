"""Refresh the guide's AutoCAD command list from a real AutoCAD (Windows, AutoCAD 2025 or later).

    1. In AutoCAD, with the APEX plugin loaded (NETLOAD Cangi.AutoCad.dll), run the command APEXCOMMANDS.
       It writes the ribbon's buttons to autocad-commands.json in the APEX log folder
       (%LOCALAPPDATA%\\APEX-GUI\\Logs) and prints the path.
    2. uv run python tools/update_autocad_commands.py PATH\\autocad-commands.json [PATH\\acad.pgp]

The dump lists each ribbon button with AutoCAD's own label, tooltip, tab, panel and the command its
macro runs. acad.pgp (in AutoCAD's Support folder, e.g. %APPDATA%\\Autodesk\\AutoCAD 2025\\R25.0\\enu\\
Support) gives the command aliases (L for LINE). Commands already in src/apex/guide/data/
autocad_commands.json get AutoCAD's label, place and tooltip; ribbon commands of the 2D drafting tabs that
are not in it yet are added. Curated entries the ribbon does not show (status bar toggles, Quick Access
commands) are kept. The id is the global command name, as the plugin's live list and its command events
use it.
"""
import argparse
import json
import re
import sys
from pathlib import Path
from typing import Dict, List, Optional

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "src" / "apex" / "guide" / "data" / "autocad_commands.json"
TIP_CHARS = 110
# Ribbon tabs used for 2D drafting; commands found only on other tabs (3D, Express Tools...) are not added.
TABS = ("Home", "Insert", "Annotate", "View")

_MACRO = re.compile(r"[_.'\s+-]*([A-Za-z][A-Za-z0-9_\-]*)")


def macro_command(macro: str) -> str:
    """The command a ribbon macro runs: "^C^C_circle _2p" -> "CIRCLE", "'_.zoom _e" -> "ZOOM"."""
    text = (macro or "").replace("^C", "").replace("^c", "").strip()
    m = _MACRO.match(text)
    return m.group(1).upper() if m else ""


def read_pgp(path: Optional[Path]) -> Dict[str, List[str]]:
    """{COMMAND: [aliases]} from acad.pgp lines such as "L,        *LINE"."""
    aliases: Dict[str, List[str]] = {}
    if path is None:
        return aliases
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        line = line.split(";", 1)[0].strip()
        m = re.match(r"^([A-Za-z0-9_\-]+)\s*,\s*\*([A-Za-z0-9_\-]+)$", line)
        if m:
            aliases.setdefault(m.group(2).upper(), []).append(m.group(1).lower())
    return aliases


def _clean(text) -> str:
    return " ".join(str(text or "").replace("\n", " ").split())


def merge(base: Dict, dump: Dict, aliases: Dict[str, List[str]]) -> Dict:
    commands = {k: dict(v) for k, v in base.get("commands", {}).items()}
    seen = set()
    for button in dump.get("buttons") or []:
        cid = (button.get("id") or macro_command(button.get("macro", ""))).upper()
        label, tab, panel = _clean(button.get("label")), _clean(button.get("tab")), _clean(button.get("panel"))
        if not cid or not label or cid in seen:
            continue          # the first button of a command is its main one (drop-downs list variants after it)
        if cid not in commands and tab not in TABS:
            continue
        seen.add(cid)
        entry = commands.setdefault(cid, {"label": label, "tip": "", "commands": [cid.lower()], "shortcut": ""})
        tip = _clean(button.get("tip"))[:TIP_CHARS]
        entry.update(label=label, tab=tab, panel=panel, ribbon="%s > %s" % (tab, panel) if panel else tab)
        if tip:
            entry["tip"] = tip
    for cid, entry in commands.items():
        typed = [cid.lower()] + [a for a in entry.get("commands") or [] if a != cid.lower()]
        for alias in aliases.get(cid, []):
            if alias not in typed:
                typed.append(alias)
        entry["commands"] = typed
    version = _clean(dump.get("version")) or base.get("autocad", "")
    return {"autocad": version, "generator": "tools/update_autocad_commands.py", "commands": dict(sorted(commands.items()))}


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("dump", type=Path, help="autocad-commands.json written by the APEXCOMMANDS command")
    parser.add_argument("pgp", type=Path, nargs="?", help="acad.pgp for the command aliases")
    parser.add_argument("--out", type=Path, default=OUT)
    args = parser.parse_args(argv)
    dump = json.loads(args.dump.read_text(encoding="utf-8-sig"))
    base = json.loads(args.out.read_text(encoding="utf-8")) if args.out.exists() else {"commands": {}}
    data = merge(base, dump, read_pgp(args.pgp))
    args.out.write_text(json.dumps(data, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    print("%d commands (AutoCAD %s) -> %s" % (len(data["commands"]), data["autocad"], args.out))
    return 0


if __name__ == "__main__":
    sys.exit(main())
