"""What the guide knows about the learner's CAD session: the open model and how it got there.

Two sources:
  - cad_state messages from a plugin (FreeCAD, QCAD and AutoCAD, see cangi_freecad.cadstate,
    plugins/qcad/telemetry.js and plugins/autocad/CadState.cs): the full state of
    the application, sent when the plugin connects and again after changes. The first one tells the
    guide about a model that was open before APEX started; each later one is compared with the
    previous to record what the user changed.
  - telemetry events, for applications that do not send a state (older plugins): object names and
    the current mode only.

summary(platform) is the text for the model prompt. It ends with a starting point that tells the
model whether to build on the open model or to start a new document.
"""
import threading
import time
from collections import deque
from typing import Deque, Dict, List, Optional

from cangi.schema import Event
from . import shape as sketch_shape

MAX_LISTED = 30          # objects named in the event-only summary
MAX_TREE = 60            # objects described in the model tree
MAX_HISTORY = 40         # changes kept per application
MAX_HISTORY_SHOWN = 15   # changes put in the prompt
MAX_CHANGES_PER_OBJECT = 3


def _count(n: int, noun: str) -> str:
    return "%d %s%s" % (n, noun, "" if n == 1 else "s")


def _workbench(name: str) -> str:
    name = name or ""
    return name[:-len("Workbench")] if name.endswith("Workbench") else name


def _shown(obj: Dict) -> str:
    label, name = obj.get("label") or obj["name"], obj["name"]
    return label if label == name else "%s (%s)" % (label, name)


def _props_text(obj: Dict) -> str:
    p = dict(obj.get("props") or {})
    if obj.get("type") == "Sketcher::SketchObject":
        parts = ["%s geometry, %s constraints" % (p.get("geometry", 0), p.get("constraints", 0))]
        if p.get("fully_constrained"):
            parts.append("fully constrained")
        elif "dof" in p:
            parts.append("%s degrees of freedom left" % p["dof"])
        if p.get("conflicting") or p.get("redundant"):
            parts.append("OVER-CONSTRAINED (%s)" % ", ".join(
                "%d %s" % (len(p[k]), k) for k in ("conflicting", "redundant") if p.get(k)))
        if p.get("named") and not p.get("constraint_list"):   # the list below names them otherwise
            parts.append("named " + ", ".join("%s=%g" % kv for kv in p["named"].items()))
        if p.get("on"):
            parts.append("on " + p["on"])
        return ", ".join(parts)
    features, tip = p.pop("features", None), p.pop("tip", None)
    parts = ["%s %s" % (k, v if not isinstance(v, bool) else str(v).lower()) for k, v in p.items()]
    if tip:
        parts.append("tip " + tip)
    if features == []:
        parts.append("empty")
    return ", ".join(parts)


def _index(state: Optional[Dict]) -> Dict:
    """{(document, object name): object} for diffing."""
    out = {}
    for doc in (state or {}).get("documents") or []:
        for obj in doc.get("objects") or []:
            out[(doc["name"], obj["name"])] = obj
    return out


def _fmt(v) -> str:
    return "%g" % v if isinstance(v, float) else str(v)


def _value_change(key: str, old, new) -> str:
    old, new = (None if old is None else _fmt(old)), (None if new is None else _fmt(new))
    if old is None:
        return "%s set to %s" % (key, new)
    if new is None:
        return "%s removed" % key
    return "%s %s -> %s" % (key, old, new)


def _object_changes(old: Dict, new: Dict) -> List[str]:
    changes = []
    po, pn = old.get("props") or {}, new.get("props") or {}
    for key in list(dict.fromkeys(list(po) + list(pn))):
        if key in ("features", "tip", "fully_constrained", "shape", "constraint_list", "conflicting", "redundant"):
            continue
        if key == "named":
            a, b = po.get(key) or {}, pn.get(key) or {}
            for n in dict.fromkeys(list(a) + list(b)):
                if a.get(n) != b.get(n):
                    changes.append(_value_change(n, a.get(n), b.get(n)))
        elif po.get(key) != pn.get(key):
            changes.append(_value_change(key, po.get(key), pn.get(key)))
    if po.get("tip") != pn.get("tip") and pn.get("tip"):
        changes.append("tip is now " + pn["tip"])
    if not po.get("fully_constrained") and pn.get("fully_constrained"):
        changes.append("now fully constrained")
    if not (po.get("conflicting") or po.get("redundant")) and (pn.get("conflicting") or pn.get("redundant")):
        changes.append("now over-constrained")
    if (old.get("label") or old["name"]) != (new.get("label") or new["name"]):
        changes.append("renamed to " + (new.get("label") or new["name"]))
    return changes


def diff(old: Optional[Dict], new: Dict) -> List[Dict]:
    """Changes from one state to the next, as {"key", "text"} entries (key merges repeats)."""
    out: List[Dict] = []
    old = old or {}
    old_docs = {d["name"]: d for d in old.get("documents") or []}
    new_docs = {d["name"]: d for d in new.get("documents") or []}
    for name in new_docs.keys() - old_docs.keys():
        out.append({"key": "doc+" + name, "text": "opened document " + new_docs[name].get("label", name)})
    for name in old_docs.keys() - new_docs.keys():
        out.append({"key": "doc-" + name, "text": "closed document " + old_docs[name].get("label", name)})
    if old.get("active_document") != new.get("active_document") and new.get("active_document") \
            and old.get("active_document") and new.get("active_document") in old_docs:
        out.append({"key": "active", "text": "switched to document " + new["active_document"]})
    if _workbench(old.get("workbench", "")) != _workbench(new.get("workbench", "")) and new.get("workbench"):
        out.append({"key": "workbench", "text": "switched to the %s workbench" % _workbench(new["workbench"])})
    a, b = _index(old), _index(new)
    for key in b.keys() - a.keys():
        if key[0] in old_docs:   # objects of a newly opened document are not listed one by one
            obj = b[key]
            where = " in " + obj["parent"] if obj.get("parent") else ""
            out.append({"key": "add:%s/%s" % key, "text": "added %s (%s)%s" % (_shown(obj), obj["type"], where)})
    for key in a.keys() - b.keys():
        if key[0] in new_docs:
            out.append({"key": "del:%s/%s" % key, "text": "deleted " + _shown(a[key])})
    for key in a.keys() & b.keys():
        changes = _object_changes(a[key], b[key])
        if changes:
            text = "%s: %s" % (_shown(b[key]), "; ".join(changes[:MAX_CHANGES_PER_OBJECT]))
            out.append({"key": "chg:%s/%s" % key, "text": text, "before": a[key], "after": b[key]})
        if b[key].get("error") and not a[key].get("error"):
            out.append({"key": "err:%s/%s" % key, "text": "%s now fails to recompute" % _shown(b[key])})
        elif a[key].get("error") and not b[key].get("error"):
            out.append({"key": "err:%s/%s" % key, "text": "%s recomputes again" % _shown(b[key])})
    oe, ne = old.get("edit") or {}, new.get("edit") or {}
    if oe.get("object") != ne.get("object") or oe.get("document") != ne.get("document"):
        if oe.get("object"):
            out.append({"key": "edit", "text": "closed %s" % oe["object"]})
        if ne.get("object"):
            out.append({"key": "edit", "text": "opened %s for editing" % ne["object"]})
    return out


class ContextTracker:
    """Keeps, per application, the latest CAD state, a history of changes, and an event fallback."""

    def __init__(self, clock=time.time, max_history: int = MAX_HISTORY):
        self._lock = threading.Lock()
        self._clock = clock
        self._max_history = max_history
        self._objects: Dict[str, Dict[str, str]] = {}
        self._mode: Dict[str, str] = {}
        self._state: Dict[str, Dict] = {}
        self._history: Dict[str, Deque[Dict]] = {}
        self._attached: Dict[str, str] = {}

    # ----- input -------------------------------------------------------------------------------

    def update(self, event: Event) -> None:
        with self._lock:
            objs = self._objects.setdefault(event.platform, {})
            if event.command_context:
                self._mode[event.platform] = event.command_context
            if event.event_type in ("object_created", "object_modified") and event.entity_id:
                objs[event.entity_id] = event.entity_type
            elif event.event_type == "object_deleted":
                objs.pop(event.entity_id, None)
            elif event.event_type == "document_closed":
                objs.clear()

    def set_state(self, platform: str, state: Dict, reason: str = "change") -> None:
        """A full state from a plugin; reason "connect" when the plugin has just (re)connected."""
        if not isinstance(state, dict):
            return
        with self._lock:
            previous = self._state.get(platform)
            history = self._history.setdefault(platform, deque(maxlen=self._max_history))
            now = self._clock()
            if previous is None:
                count = sum(len(d.get("objects") or []) for d in state.get("documents") or [])
                if count:
                    self._attached[platform] = (
                        "APEX connected while the user already had work open; the model below was read in "
                        "full at that point (%s in %s), so changes made before then are not in the history."
                        % (_count(count, "object"), _count(len(state.get("documents") or []), "document")))
                else:
                    self._attached[platform] = ""
            else:
                for change in diff(previous, state):
                    self._record(history, change, now)
            self._state[platform] = state

    def _record(self, history: Deque[Dict], change: Dict, now: float) -> None:
        """Append a change; a repeat of the last change (same object dragged again) replaces it."""
        last = history[-1] if history else None
        if last is not None and last["key"] == change["key"] and change["key"].startswith("chg:"):
            merged = _object_changes(last["before"], change["after"])
            if merged:
                obj_text = change["text"].split(":", 1)[0]
                last.update(text="%s: %s" % (obj_text, "; ".join(merged[:MAX_CHANGES_PER_OBJECT])),
                            after=change["after"], t=now)
            else:
                history.pop()   # changed and changed back: nothing to report
            return
        history.append(dict(change, t=now))

    # ----- output ------------------------------------------------------------------------------

    def history(self, platform: str) -> List[str]:
        with self._lock:
            return [h["text"] for h in self._history.get(platform, ())]

    def state(self, platform: str) -> Optional[Dict]:
        with self._lock:
            return self._state.get(platform)

    def summary(self, platform: str) -> str:
        with self._lock:
            state = self._state.get(platform)
            if state is None:
                objs = list(self._objects.get(platform, {}).items())[:MAX_LISTED]
                mode = self._mode.get(platform, "unknown")
                listed = ", ".join("%s (%s)" % (k, v or "object") for k, v in objs) or "none"
                return "mode: %s; objects: %s" % (mode, listed)
            history = [h["text"] for h in self._history.get(platform, ())][-MAX_HISTORY_SHOWN:]
            attached = self._attached.get(platform, "")
        if platform == "qcad":
            return describe_qcad(state, history, attached)
        if platform == "autocad":
            return describe_autocad(state, history, attached)
        return describe(state, history, attached)


def describe(state: Dict, history: List[str], attached: str = "") -> str:
    lines = []
    wb = _workbench(state.get("workbench", ""))
    edit = state.get("edit") or {}
    head = "Workbench: %s." % (wb or "unknown")
    if edit.get("object"):
        head += " Editing %s in document %s." % (edit["object"], edit.get("document", "?"))
    lines.append(head)
    docs = state.get("documents") or []
    active = state.get("active_document")
    if not docs:
        lines.append("Open documents: none.")
    else:
        lines.append("Open documents: " + ", ".join(_doc_text(d, d["name"] == active) for d in docs) + ".")
    current = next((d for d in docs if d["name"] == active), docs[0] if len(docs) == 1 else None)
    if current is not None:
        lines.append(_tree(current))
    if state.get("selection"):
        lines.append("Selected: " + ", ".join(state["selection"]) + ".")
    panel = state.get("task_panel") or {}
    if panel.get("fields"):
        lines.append("Open task panel%s, fields and buttons: %s." % (
            " (%s)" % panel["title"] if panel.get("title") else "", ", ".join(panel["fields"])))
    if attached:
        lines.append(attached)
    if history:
        lines.append("Recent changes by the user (oldest first):\n" + "\n".join("- " + h for h in history))
    lines.append("Starting point: " + starting_point(state))
    return "\n".join(lines)


def _doc_text(doc: Dict, active: bool) -> str:
    n = len(doc.get("objects") or [])
    notes = ["active"] if active else []
    notes.append(_count(n, "object"))
    if not doc.get("file"):
        notes.append("never saved")
    return "%s (%s)" % (doc.get("label") or doc["name"], ", ".join(notes))


def _tree(doc: Dict) -> str:
    objs = doc.get("objects") or []
    if not objs:
        return "Model tree of %s: empty." % (doc.get("label") or doc["name"])
    names = {o["name"] for o in objs}
    children: Dict[Optional[str], List[Dict]] = {}
    for o in objs:
        parent = o.get("parent") if o.get("parent") in names else None
        children.setdefault(parent, []).append(o)
    out, count = [], [0]

    def walk(parent, depth):
        for o in children.get(parent, []):
            if count[0] >= MAX_TREE:
                return
            count[0] += 1
            props = _props_text(o)
            out.append("%s- %s [%s]%s%s" % ("  " * depth, _shown(o), o["type"], (": " + props) if props else "",
                                            "  FAILS TO RECOMPUTE" if o.get("error") else ""))
            for line in sketch_shape.describe((o.get("props") or {}).get("shape") or []):
                out.append("%s    %s" % ("  " * depth, line))
            for line in sketch_shape.describe_constraints(o.get("props") or {}):
                out.append("%s    %s" % ("  " * depth, line))
            walk(o["name"], depth + 1)
    walk(None, 0)
    more = len(objs) - count[0]
    if more > 0 or doc.get("truncated"):
        out.append("- ... and more objects not listed")
    return "Model tree of %s:\n%s" % (doc.get("label") or doc["name"], "\n".join(out))


def starting_point(state: Dict) -> str:
    docs = state.get("documents") or []
    if not docs:
        return "nothing is open, so the plan must start by creating a new document."
    active = next((d for d in docs if d["name"] == state.get("active_document")), None)
    if active is None:
        return ("documents are open but none is active; tell the user which one to click in the tree, "
                "or start a new document if the request is for a new part.")
    n = len(active.get("objects") or [])
    name = active.get("label") or active["name"]
    if n == 0:
        return "document %s is open and empty; build in it and do not create another document." % name
    text = ("the user already has a model in %s (%s). If the request is about this model (change, "
            "fix, improve or add to it), work on these objects by their names and skip steps for anything "
            "that already exists. Start a new document only if the user asks for a new, separate part."
            % (name, _count(n, "object")))
    sketch = sketch_focus(state, active)
    return text + (" " + sketch if sketch else "")


SKETCH_TYPE = "Sketcher::SketchObject"


def current_sketch(state: Dict, doc: Dict):
    """(sketch object, how it was found) the user is most likely working on: the one being edited,
    else a selected one, else the last in the tree. (None, "") when the document has no sketch."""
    sketches = [o for o in doc.get("objects") or [] if o.get("type") == SKETCH_TYPE]
    if not sketches:
        return None, ""
    by_name = {o["name"]: o for o in sketches}
    edit = state.get("edit") or {}
    if edit.get("document") == doc["name"] and edit.get("object") in by_name:
        return by_name[edit["object"]], "edit"
    for sel in state.get("selection") or []:
        parts = sel.split(".")
        if len(parts) >= 2 and parts[0] == doc["name"] and parts[1] in by_name:
            return by_name[parts[1]], "selected"
    return sketches[-1], "last"


def sketch_focus(state: Dict, doc: Dict) -> str:
    """Which sketch a drawing request should change. Default: the current sketch, not a new one."""
    sketch, how = current_sketch(state, doc)
    if sketch is None:
        return ("There is no sketch yet: a request to draw something needs a new sketch (on a face or a "
                "base plane).")
    shown = _shown(sketch)
    unless = ("Unless the user asks for a new or separate sketch, or the change needs a different plane or "
              "face, draw in %s and do not create a new sketch" % shown)
    if how == "edit":
        return "Sketch %s is open for editing now. %s; it is already open, so do not tell them to open it." % (
            shown, unless)
    where = "selected" if how == "selected" else "the most recent sketch"
    return ("Sketch %s is %s; no sketch is open for editing. %s; begin with a step that opens it "
            "(double-click it in the model tree), then continue with the steps that make the change."
            % (shown, where, unless))



# ----- QCAD ------------------------------------------------------------------------------------------
# The QCAD plugin sends the same shape as FreeCAD, so diff() and the history work unchanged:
#   {"application": "QCAD 3.32.6", "active_document": name, "selection": [entity names], "tool": label,
#    "documents": [{"name", "label", "units", "current_layer", "layers": [...], "extent": "(x, y) to (x, y)",
#                   "truncated": int, "objects": [{"name", "label", "type", "layer", "props": {...}}]}]}
# props hold the geometry as text, e.g. {"from": "(0, 0)", "to": "(80, 0)", "length": 80}.

def _entity_text(obj: Dict) -> str:
    props = ", ".join("%s %s" % (k, _fmt(v)) for k, v in (obj.get("props") or {}).items())
    layer = " on layer %s" % obj["layer"] if obj.get("layer") else ""
    return "- %s%s%s" % (obj.get("label") or obj["name"], layer, ": " + props if props else "")


def describe_qcad(state: Dict, history: List[str], attached: str = "") -> str:
    lines = []
    docs = state.get("documents") or []
    active = state.get("active_document")
    doc = next((d for d in docs if d["name"] == active), docs[0] if docs else None)
    if doc is None:
        lines.append("No drawing is open.")
    else:
        layers = doc.get("layers") or []
        current = doc.get("current_layer")
        layer_text = ", ".join("%s (current)" % n if n == current else n for n in layers) or "0"
        head = "Drawing: %s (units %s). Layers: %s." % (doc.get("label") or doc["name"], doc.get("units") or "mm",
                                                        layer_text)
        if doc.get("extent"):
            head += " Extent: %s." % doc["extent"]
        lines.append(head)
        objects = doc.get("objects") or []
        if objects:
            shown = objects[:MAX_TREE]
            more = len(objects) - len(shown) + int(doc.get("truncated") or 0)
            lines.append("Entities (%d):\n%s%s" % (len(objects) + int(doc.get("truncated") or 0),
                                                   "\n".join(_entity_text(o) for o in shown),
                                                   "\n- ... %d more" % more if more > 0 else ""))
        else:
            lines.append("Entities: none (empty drawing).")
        others = [d.get("label") or d["name"] for d in docs if d is not doc]
        if others:
            lines.append("Other open drawings: " + ", ".join(others) + ".")
    lines.append("Active tool: %s." % state["tool"] if state.get("tool") else "No tool is running.")
    if state.get("selection"):
        lines.append("Selected: " + ", ".join(state["selection"]) + ".")
    if attached:
        lines.append(attached)
    if history:
        lines.append("Recent changes by the user (oldest first):\n" + "\n".join("- " + h for h in history))
    lines.append("Starting point: " + qcad_starting_point(doc))
    return "\n".join(lines)


def qcad_starting_point(doc: Optional[Dict]) -> str:
    if doc is None:
        return "no drawing is open; start with New (NewFile)."
    count = len(doc.get("objects") or []) + int(doc.get("truncated") or 0)
    if not count:
        return ("the drawing %s is empty; draw in it, starting at the origin (0, 0) unless the user gives other "
                "coordinates." % (doc.get("label") or doc["name"]))
    return ("the drawing %s has %s; build on them and use their coordinates. Start a new drawing only if the "
            "user asks for one." % (doc.get("label") or doc["name"], _count(count, "entity").replace("entitys", "entities")))


# ----- AutoCAD ---------------------------------------------------------------------------------------
# The AutoCAD plugin (plugins/autocad/CadState.cs) sends the QCAD shape, so diff() and the history work
# unchanged, plus the running command and the drafting modes that change how points are picked:
#   {"application": "AutoCAD 2025", "active_document": name, "command": "LINE" or "", "space": "Model",
#    "selection": [labels], "modes": {"ortho": bool, "polar": bool, "osnap": bool, "osnap_modes": [...],
#                                     "dynamic_input": bool, "grid": bool, "snap": bool},
#    "documents": [{"name", "label", "file", "units", "current_layer", "layers", "extent", "truncated",
#                   "objects": [{"name": handle, "label": "Line 2A1", "type", "layer", "props": {...}}]}]}

def _on_off(value) -> str:
    return "on" if value else "off"


def _modes_text(modes: Dict) -> str:
    if not modes:
        return ""
    snaps = ", ".join(modes.get("osnap_modes") or [])
    osnap = _on_off(modes.get("osnap")) + (" (%s)" % snaps if modes.get("osnap") and snaps else "")
    return "Drafting modes: Object Snap %s, Ortho %s, Polar %s, Dynamic Input %s, Grid %s, Snap %s." % (
        osnap, _on_off(modes.get("ortho")), _on_off(modes.get("polar")), _on_off(modes.get("dynamic_input")),
        _on_off(modes.get("grid")), _on_off(modes.get("snap")))


def describe_autocad(state: Dict, history: List[str], attached: str = "") -> str:
    lines = []
    docs = state.get("documents") or []
    active = state.get("active_document")
    doc = next((d for d in docs if d["name"] == active), docs[0] if docs else None)
    if doc is None:
        lines.append("No drawing is open.")
    else:
        layers = doc.get("layers") or []
        current = doc.get("current_layer")
        layer_text = ", ".join("%s (current)" % n if n == current else n for n in layers) or "0"
        head = "Drawing: %s (units %s%s). Layers: %s." % (
            doc.get("label") or doc["name"], doc.get("units") or "unitless",
            "" if doc.get("file") else ", never saved", layer_text)
        if doc.get("extent"):
            head += " Extent: %s." % doc["extent"]
        if state.get("space") and state["space"] != "Model":
            head += " The user is in a layout (%s), not in model space." % state["space"]
        lines.append(head)
        objects = doc.get("objects") or []
        truncated = int(doc.get("truncated") or 0)
        if objects:
            shown = objects[:MAX_TREE]
            more = len(objects) - len(shown) + truncated
            lines.append("Objects (%d):\n%s%s" % (len(objects) + truncated, "\n".join(_entity_text(o) for o in shown),
                                                   "\n- ... %d more" % more if more > 0 else ""))
        else:
            lines.append("Objects: none (empty drawing).")
        others = [d.get("label") or d["name"] for d in docs if d is not doc]
        if others:
            lines.append("Other open drawings: " + ", ".join(others) + ".")
    lines.append("Running command: %s." % state["command"] if state.get("command") else "No command is running.")
    modes = _modes_text(state.get("modes") or {})
    if modes:
        lines.append(modes)
    if state.get("selection"):
        lines.append("Selected: " + ", ".join(state["selection"]) + ".")
    if attached:
        lines.append(attached)
    if history:
        lines.append("Recent changes by the user (oldest first):\n" + "\n".join("- " + h for h in history))
    lines.append("Starting point: " + autocad_starting_point(doc))
    return "\n".join(lines)


def autocad_starting_point(doc: Optional[Dict]) -> str:
    if doc is None:
        return "no drawing is open; start with New (QNEW)."
    name = doc.get("label") or doc["name"]
    count = len(doc.get("objects") or []) + int(doc.get("truncated") or 0)
    if not count:
        return ("the drawing %s is empty; draw in it, starting at the origin (0,0) unless the user gives other "
                "coordinates." % name)
    return ("the drawing %s has %s; build on them and use their coordinates. Start a new drawing only if the "
            "user asks for one." % (name, _count(count, "object")))
