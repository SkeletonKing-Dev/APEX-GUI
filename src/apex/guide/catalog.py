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
from typing import Dict, List, Optional, Set

DATA = Path(__file__).with_name("data") / "freecad_commands.json"

# Not a FreeCAD command: the plugin outlines the workbench drop-down for it.
WORKBENCH_SELECTOR = "Std_Workbench"

# Sections of the tool list in the prompt: (title, workbench, toolbars). A tool goes to the section of
# its toolbar, else of its workbench; tools of other workbenches get a "<name> workbench" line.
SECTIONS = (
    ("Part Design workbench", "PartDesignWorkbench", ("Part Design Helper Features", "Part Design Modeling Features",
                                                      "Part Design Dress-Up Features",
                                                      "Part Design Transformation Features")),
    ("Sketch editing (only while a sketch is open)", "SketcherWorkbench", (
        "Edit Mode", "Geometries", "Constraints", "Sketcher Tools", "B-Spline Tools", "Visual Helpers", "Sketcher")),
    ("Part workbench", "PartWorkbench", ("Solids", "Part Tools", "Boolean Tools", "Structure")),
    ("General", "General", ("View", "File", "Edit", "Workbench")),
)


# Always in the prompt: the workbenches a learner mostly uses (other tools are retrieved per question,
# see toolsearch.py).
CORE_WORKBENCHES = ("PartDesignWorkbench", "SketcherWorkbench", "PartWorkbench", "General")


def _load_freecad():
    """({id: label}, {id: toolbar}, drop-down entries, {id: tool info}, {workbench: name}, core ids)."""
    data = json.loads(DATA.read_text(encoding="utf-8"))
    commands = data["commands"]
    labels = {k: v["label"] for k, v in commands.items()}
    toolbars = {k: v["toolbar"] for k, v in commands.items()}
    grouped = {k for k, v in commands.items() if v.get("group")}
    tools = {k: dict(v) for k, v in commands.items()}
    labels[WORKBENCH_SELECTOR] = "workbench drop-down (for a step that switches workbench)"
    toolbars[WORKBENCH_SELECTOR] = "Workbench"
    tools[WORKBENCH_SELECTOR] = {"label": "Workbench", "tip": "switch workbench", "toolbar": "Workbench",
                                 "workbenches": ["General"]}
    names = dict(data.get("workbenches") or {}, General="General")
    core = {k for k, v in tools.items() if set(v.get("workbenches") or []) & set(CORE_WORKBENCHES)}
    return labels, toolbars, grouped, tools, names, core


FREECAD, FREECAD_TOOLBARS, FREECAD_GROUPED, FREECAD_TOOLS, FREECAD_WORKBENCHES, FREECAD_CORE = _load_freecad()

# ----- QCAD ------------------------------------------------------------------------------------------
# Generated from a real QCAD (tools/update_qcad_commands.py). The id is the action's script class
# (Line2P); "panel" is the CAD toolbar panel on the left that holds the tool (Line, Circle, Modify...).

QCAD_DATA = Path(__file__).with_name("data") / "qcad_commands.json"

# Always in the prompt: the everyday 2D drafting tools. The rest are retrieved per question.
QCAD_CORE_IDS = (
    "NewFile", "Save", "Undo", "Redo", "Delete", "SelectAll", "DeselectAll", "AutoZoom",
    "Line2P", "LineHorizontal", "LineVertical", "LineAngle", "LineParallel", "DrawPolyline",
    "ShapeRectanglePP", "ShapeRectangleSize", "CircleCR", "Circle2P", "Circle3P", "ArcCPA", "Arc3P",
    "Translate", "Rotate", "Scale", "Mirror", "Trim", "Offset", "Round", "Bevel",
    "DimRotated", "DimHorizontal", "DimVertical", "DimAligned", "DimRadial", "DimDiametric", "DimAngular",
    "SnapAuto", "SnapFree", "SnapGrid", "SnapEnd", "SnapMiddle", "SnapCenter", "SnapIntersection",
    "RestrictOrthogonal", "RestrictOff", "AddLayer",
)


# Panels whose button labels only make sense with the panel name ("Center, Radius", "End", "Aligned").
QCAD_QUALIFIED = ("Circle", "Arc", "Ellipse", "Dimension", "Snap", "Spline", "Point")


def qcad_label(info: Dict) -> str:
    """The label with its panel when the label alone is ambiguous: "Center, Radius" -> "Circle: Center,
    Radius", while "Line from 2 Points" and "Trim" stay as they are."""
    label, panel = info["label"], info.get("panel") or ""
    if panel in QCAD_QUALIFIED and panel.lower() not in label.lower():
        return "%s: %s" % (panel, label)
    return label


def qualify_live(platform: str, live: Dict) -> Dict:
    """A cad_commands message with QCAD or AutoCAD labels qualified as in the base list ("Center, Radius"
    from QCAD becomes "Circle: Center, Radius", "Linear" from AutoCAD "Dimension: Linear"), so the live
    labels do not undo the qualification."""
    if platform not in ("qcad", "autocad") or not live.get("labels"):
        return live
    if platform == "autocad":
        labels = {k: autocad_label(k, {"label": str(v), "panel": AUTOCAD_PANELS.get(k, "").split(" > ")[-1]})
                  for k, v in live["labels"].items()}
        return dict(live, labels=labels)
    labels = {k: qcad_label({"label": str(v), "panel": QCAD_PANELS.get(k, "")}) for k, v in live["labels"].items()}
    return dict(live, labels=labels)


def _load_qcad():
    """({id: label}, {id: panel}, {id: tool info}, core ids)."""
    commands = json.loads(QCAD_DATA.read_text(encoding="utf-8"))["commands"]
    labels = {k: qcad_label(v) for k, v in commands.items()}
    panels = {k: v.get("panel") or v.get("group", "").split("/")[0] for k, v in commands.items()}
    tools = {}
    for k, v in commands.items():
        words = " ".join([v.get("tip", ""), v.get("menu", ""), " ".join(v.get("commands") or [])])
        tools[k] = dict(v, label=labels[k], tip=words.strip(), toolbar=panels[k], workbenches=[])
    return labels, panels, tools, {k for k in QCAD_CORE_IDS if k in commands}


QCAD, QCAD_PANELS, QCAD_TOOLS, QCAD_CORE = _load_qcad()


def qcad_tools_text(catalog: Dict[str, str], tools: Optional[Dict[str, Dict]] = None) -> str:
    """QCAD tool list for the prompt: one line per CAD toolbar panel, "id=Label (type: alias)"."""
    if not catalog:
        return "  (none)"
    tools = QCAD_TOOLS if tools is None else tools
    groups: Dict[str, List[str]] = {}
    for k in catalog:
        info = tools.get(k) or {}
        aliases = info.get("commands") or []
        short = min(aliases, key=len) if aliases else ""
        groups.setdefault(info.get("toolbar") or "Other", []).append(
            "%s=%s%s" % (k, catalog[k], " (type %s)" % short if short else ""))
    return "\n".join("  %s: %s" % (panel, "; ".join(items)) for panel, items in sorted(groups.items()))


# ----- AutoCAD ---------------------------------------------------------------------------------------
# A curated list for AutoCAD 2025's Drafting & Annotation workspace (data/autocad_commands.json; refresh
# it from a real AutoCAD with tools/update_autocad_commands.py). The id is AutoCAD's global command name
# (LINE, CIRCLE): what the user types, what the plugin's CommandWillStart events carry and what its ribbon
# buttons run. "ribbon" is where the button is, as "tab > panel" (Home > Draw).

AUTOCAD_DATA = Path(__file__).with_name("data") / "autocad_commands.json"

# Always in the prompt: the everyday 2D drafting commands. The rest are retrieved per question.
AUTOCAD_CORE_IDS = (
    "QNEW", "QSAVE", "U", "MREDO", "ERASE", "ZOOM", "PAN", "PROPERTIES",
    "LINE", "PLINE", "CIRCLE", "ARC", "RECTANG", "POLYGON", "HATCH",
    "MOVE", "COPY", "ROTATE", "MIRROR", "SCALE", "TRIM", "EXTEND", "OFFSET", "FILLET", "CHAMFER",
    "EXPLODE", "JOIN", "ARRAYRECT", "ARRAYPOLAR",
    "DIM", "DIMLINEAR", "DIMALIGNED", "DIMANGULAR", "DIMRADIUS", "DIMDIAMETER", "MTEXT",
    "LAYER", "OSNAP", "ORTHO",
)

# Ribbon labels that only make sense with their panel ("Create" on the Block panel, "Off" on Layers).
AUTOCAD_QUALIFIERS = {"Layers": "Layer", "Block": "Block", "Utilities": "Utilities"}


def autocad_label(tool: str, info: Dict) -> str:
    """The ribbon label, qualified when it is ambiguous alone: DIMLINEAR "Linear" -> "Dimension: Linear",
    BLOCK "Create" -> "Block: Create"; "Line" and "Trim" stay as they are."""
    label = info["label"]
    qualifier = "Dimension" if tool.startswith("DIM") else AUTOCAD_QUALIFIERS.get(info.get("panel") or "", "")
    if qualifier and qualifier.lower() not in label.lower():
        return "%s: %s" % (qualifier, label)
    return label


def _load_autocad():
    """({id: label}, {id: ribbon "tab > panel"}, {id: tool info}, core ids)."""
    commands = json.loads(AUTOCAD_DATA.read_text(encoding="utf-8"))["commands"]
    labels = {k: autocad_label(k, v) for k, v in commands.items()}
    ribbon = {k: v.get("ribbon") or v.get("panel") or "" for k, v in commands.items()}
    tools = {}
    for k, v in commands.items():
        words = " ".join([v.get("tip", ""), " ".join(v.get("commands") or [])])
        tools[k] = dict(v, label=labels[k], tip=words.strip(), toolbar=ribbon[k], workbenches=[])
    return labels, ribbon, tools, {k for k in AUTOCAD_CORE_IDS if k in commands}


AUTOCAD, AUTOCAD_PANELS, AUTOCAD_TOOLS, AUTOCAD_CORE = _load_autocad()


def autocad_tools_text(catalog: Dict[str, str], tools: Optional[Dict[str, Dict]] = None) -> str:
    """AutoCAD tool list for the prompt: one line per ribbon panel, "id=Label (alias)" where an alias is
    shorter than the command name."""
    if not catalog:
        return "  (none)"
    tools = AUTOCAD_TOOLS if tools is None else tools
    groups: Dict[str, List[str]] = {}
    for k in catalog:
        info = tools.get(k) or {}
        aliases = [a for a in info.get("commands") or [] if len(a) < len(k)]
        short = min(aliases, key=len).upper() if aliases else ""
        groups.setdefault(info.get("toolbar") or "Other", []).append(
            "%s=%s%s" % (k, catalog[k], " (alias %s)" % short if short else ""))
    return "\n".join("  %s: %s" % (panel, "; ".join(items)) for panel, items in sorted(groups.items()))


APP_NAMES = {"freecad": "FreeCAD 1.x", "autocad": "AutoCAD", "qcad": "QCAD"}
CATALOGS: Dict[str, Dict[str, str]] = {"freecad": FREECAD, "qcad": QCAD, "autocad": AUTOCAD}
TOOLBARS: Dict[str, Dict[str, str]] = {"freecad": FREECAD_TOOLBARS, "qcad": QCAD_PANELS, "autocad": AUTOCAD_PANELS}
TOOLS: Dict[str, Dict[str, Dict]] = {"freecad": FREECAD_TOOLS, "qcad": QCAD_TOOLS,   # full info, for retrieval
                                     "autocad": AUTOCAD_TOOLS}
WORKBENCHES: Dict[str, Dict[str, str]] = {"freecad": FREECAD_WORKBENCHES, "qcad": {}, "autocad": {}}
CORE: Dict[str, Set[str]] = {"freecad": FREECAD_CORE, "qcad": QCAD_CORE, "autocad": AUTOCAD_CORE}
# Base entries a live registry may not list although they exist (drop-down entries, pseudo ids).
KEEP: Dict[str, Set[str]] = {"freecad": FREECAD_GROUPED | {WORKBENCH_SELECTOR}, "qcad": set(), "autocad": set()}

MAX_ADDED = 2000        # buttons from the user's toolbars added (only retrieved ones reach the prompt)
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


def home_workbench(tool: str, workbenches: List[str]) -> str:
    """The workbench a tool is filed under: a core one, else the one its id names (Draft_Line -> Draft),
    else the first."""
    prefix = tool.split("_", 1)[0].lower()
    ranked = sorted(workbenches, key=lambda w: (w not in CORE_WORKBENCHES, not w.lower().startswith(prefix), w))
    return ranked[0] if ranked else ""


def tools_text(catalog: Dict[str, str], toolbars: Optional[Dict[str, str]] = None,
               tools: Optional[Dict[str, Dict]] = None, workbench_names: Optional[Dict[str, str]] = None) -> str:
    """The tool list for the prompt: one line per section, "id=Label" entries. Core tools by toolbar
    section; others (retrieved for the question) by workbench."""
    if not catalog:
        return "  (none)"
    toolbars = FREECAD_TOOLBARS if toolbars is None else toolbars
    tools = FREECAD_TOOLS if tools is None else tools
    workbench_names = FREECAD_WORKBENCHES if workbench_names is None else workbench_names
    section_of_toolbar = {bar: title for title, _, bars in SECTIONS for bar in bars}
    section_of_workbench = {wb: title for title, wb, _ in SECTIONS}
    groups: Dict[str, List[str]] = {title: [] for title, _, _ in SECTIONS}
    for k in catalog:
        title = section_of_toolbar.get(toolbars.get(k))
        if title is None:
            wb = home_workbench(k, (tools.get(k) or {}).get("workbenches") or [])
            title = section_of_workbench.get(wb) or ("%s workbench" % workbench_names.get(wb, wb) if wb else "Other")
        groups.setdefault(title, []).append(k)
    core_titles = [title for title, _, _ in SECTIONS]
    order = core_titles + sorted((t for t in groups if t not in core_titles), key=lambda t: (t == "Other", t))
    return "\n".join("  %s: %s" % (t, "; ".join("%s=%s" % (k, catalog[k]) for k in groups[t]))
                     for t in order if groups.get(t))
