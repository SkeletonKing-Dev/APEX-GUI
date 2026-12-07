"""Command ids the model may highlight, per platform. Ids outside the catalog are dropped from plans.

Two sources, merged (merge_live):
  - a base list per application, generated from the application where possible;
  - the live list a plugin sends on connect ({"op": "cad_commands"}, see cangi_freecad.commands): the
    user's own labels (their version and language), the commands their application really has, and
    the buttons on their toolbars (addons, custom toolbars). Any application's plugin can send it; an
    application without a base list works from the live list alone.

FreeCAD's list is generated from a real FreeCAD (tools/update_freecad_commands.py) into
data/freecad_commands.json: every toolbar command of Part Design, Part and Sketcher, with FreeCAD's
own label, so the model names buttons as the user sees them ("New Body", not "Create Body"), and
any of them can be highlighted, including tools inside drop-down groups (Triangle, Horizontal
Constraint...).
"""
import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional, Set, Tuple

DATA = Path(__file__).with_name("data") / "freecad_commands.json"

# Not a FreeCAD command: the plugin outlines the workbench drop-down for it.
WORKBENCH_SELECTOR = "Std_Workbench"

# Toolbar -> section of the tool list in the prompt.
SECTIONS = (
    ("Part Design (Part Design workbench)", ("Part Design Helper Features", "Part Design Modeling Features",
                                            "Part Design Dress-Up Features", "Part Design Transformation Features")),
    ("Sketch editing (only while a sketch is open)", ("Edit Mode", "Geometries", "Constraints", "Sketcher Tools",
                                                      "B-Spline Tools", "Visual Helpers", "Sketcher")),
    ("Part (Part workbench)", ("Solids", "Part Tools", "Boolean Tools", "Structure")),
    ("General", ("View", "File", "Edit", "Workbench")),
)


def _load_freecad() -> Tuple[Dict[str, str], Dict[str, str], Set[str]]:
    """({id: label}, {id: toolbar}, ids that are entries of a drop-down group)."""
    commands = json.loads(DATA.read_text(encoding="utf-8"))["commands"]
    labels = {k: v["label"] for k, v in commands.items()}
    toolbars = {k: v["toolbar"] for k, v in commands.items()}
    grouped = {k for k, v in commands.items() if v.get("group")}
    for name, label in (("Std_New", "New"), ("Std_Save", "Save")):
        labels.setdefault(name, label)
        toolbars.setdefault(name, "File")
    labels[WORKBENCH_SELECTOR] = "workbench drop-down (for a step that switches workbench)"
    toolbars[WORKBENCH_SELECTOR] = "Workbench"
    return labels, toolbars, grouped


FREECAD, FREECAD_TOOLBARS, FREECAD_GROUPED = _load_freecad()

APP_NAMES = {"freecad": "FreeCAD 1.x", "autocad": "AutoCAD", "qcad": "QCAD"}
CATALOGS: Dict[str, Dict[str, str]] = {"freecad": FREECAD}
TOOLBARS: Dict[str, Dict[str, str]] = {"freecad": FREECAD_TOOLBARS}
# Base entries a live registry may not list although they exist (drop-down entries, pseudo ids).
KEEP: Dict[str, Set[str]] = {"freecad": FREECAD_GROUPED | {WORKBENCH_SELECTOR}}

MAX_ADDED = 80          # buttons from the user's toolbars added to the list (keeps the prompt small)
MAX_LABEL = 60


@dataclass
class Merge:
    labels: Dict[str, str]
    toolbars: Dict[str, str]
    relabelled: int = 0
    dropped: List[str] = field(default_factory=list)
    added: int = 0
    seen: int = 0            # base tools the app's live list mentions (by label or toolbar button)
    on_toolbars: int = 0     # base tools among the app's toolbar buttons (what a live-only list would hold)
    base: int = 0

    def summary(self) -> str:
        return ("%d tools: %d of the %d base tools named by the app (%d on its loaded toolbars), "
                "%d relabelled, %d added from its toolbars, %d dropped" % (
                    len(self.labels), self.seen, self.base, self.on_toolbars, self.relabelled, self.added,
                    len(self.dropped)))


def _label(value) -> str:
    return " ".join(str(value or "").split())[:MAX_LABEL]


def merge_live(base: Dict[str, str], base_toolbars: Dict[str, str], keep: Set[str], live: Dict,
               drop_missing: bool = False) -> Merge:
    """Base list + a plugin's cad_commands message.

    live["labels"]  {id: label} from the application's command registry (may be empty);
    live["toolbar"] {id: [label, toolbar]} buttons on the user's toolbars now.
    Labels from the application win. With drop_missing, a base id is dropped when the registry is given
    and has neither it nor a button for it (unless it is in keep). Off by default: a registry often
    lists a command only once its workbench was opened (FreeCAD's Part_Tube), so "not listed" does not
    mean "not there"; a step whose button cannot be found still gets a hint in the dock. Toolbar buttons not in the base are added (at most
    MAX_ADDED), so addon and custom buttons can be named and highlighted too."""
    labels_live = {str(k): _label(v) for k, v in (live.get("labels") or {}).items() if _label(v)}
    toolbar_live = {}
    for k, v in (live.get("toolbar") or {}).items():
        if isinstance(v, (list, tuple)) and v and _label(v[0]):
            toolbar_live[str(k)] = (_label(v[0]), _label(v[1]) if len(v) > 1 else "")
    out = Merge({}, dict(base_toolbars), base=len(base))
    for k, label in base.items():
        new = labels_live.get(k) or (toolbar_live[k][0] if k in toolbar_live else None)
        out.seen += new is not None
        out.on_toolbars += k in toolbar_live
        if new is None and labels_live and drop_missing and k not in keep:
            out.dropped.append(k)
            continue
        if k == WORKBENCH_SELECTOR or new is None:
            new = label
        elif new != label:
            out.relabelled += 1
        out.labels[k] = new
    for k, (label, toolbar) in toolbar_live.items():
        if k in out.labels or out.added >= MAX_ADDED:
            continue
        out.labels[k] = label
        out.toolbars.setdefault(k, toolbar)
        out.added += 1
    return out


def tools_text(catalog: Dict[str, str], toolbars: Optional[Dict[str, str]] = None) -> str:
    """The tool list for the prompt: one line per section, "id=Label" entries."""
    if not catalog:
        return "  (none)"
    toolbars = FREECAD_TOOLBARS if toolbars is None else toolbars
    placed = set()
    lines: List[str] = []
    for title, names in SECTIONS:
        ids = [k for k in catalog if toolbars.get(k) in names]
        if ids:
            lines.append("  %s: %s" % (title, "; ".join("%s=%s" % (k, catalog[k]) for k in ids)))
            placed.update(ids)
    rest = [k for k in catalog if k not in placed]
    if rest:
        lines.append("  Other: %s" % "; ".join("%s=%s" % (k, catalog[k]) for k in rest))
    return "\n".join(lines)
