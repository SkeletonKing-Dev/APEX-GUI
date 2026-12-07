"""What is open in FreeCAD, for the guide: documents, model tree, key dimensions, workbench, selection.

The plugin sends the whole state as {"op": "cad_state", "reason": ..., "state": {...}}:
  - on every connection to APEX, so a model that was open before APEX started is known in full;
  - shortly after changes (throttled), so APEX can keep a history of what the user did.

State (plain JSON):
  {"workbench": "PartDesignWorkbench", "active_document": "Plate",
   "edit": {"document": "Plate", "object": "Sketch", "type": "Sketcher::SketchObject"} | None,
   "selection": ["Plate.Sketch.Edge3"],
   "documents": [{"name": "Plate", "label": "Plate", "file": "", "truncated": False,
                  "objects": [{"name": "Pad", "label": "Pad", "type": "PartDesign::Pad", "parent": "Body",
                               "props": {"Length": "10 mm", "Profile": "Sketch"}, "error": False}, ...]}]}

describe_document and describe_object take FreeCAD objects but only read attributes, so they are
tested with fakes. read() is the only function that imports FreeCAD.
"""
import logging

log = logging.getLogger("cangi.cadstate")

MAX_OBJECTS = 150
MAX_SHAPE = 40           # sketch elements sent per sketch
MAX_SELECTION = 20
# Helper objects every Body or Part carries; listing them only adds noise.
ORIGIN_TYPES = ("App::Origin", "App::Line", "App::Plane", "App::Point")
# Properties worth telling the guide about, when an object has them.
DIMENSIONS = ("Length", "Width", "Height", "Radius", "Radius1", "Radius2", "Angle", "Size", "Length2",
              "Depth", "Diameter", "Offset", "Occurrences")
FLAGS = ("Type", "Midplane", "Reversed", "MapMode")
LINKS = ("Profile", "BaseFeature", "Base", "Tool")


def _quantity(v):
    """'10 mm' for a FreeCAD Quantity, the plain value otherwise."""
    if hasattr(v, "Value") and hasattr(v, "Unit"):
        number, _, unit = (getattr(v, "UserString", "") or "").partition(" ")
        try:
            return ("%g %s" % (float(number.replace(",", ".")), unit)).strip()
        except ValueError:
            return round(float(v.Value), 4)
    if isinstance(v, float):
        return round(v, 4)
    if isinstance(v, (bool, int, str)):
        return v
    return None


def _uninformative(value):
    """Defaults that only add noise: unset, off, zero, detached."""
    if value is None or value is False or value in ("", "Deactivated"):
        return True
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return value == 0
    return isinstance(value, str) and value.split(" ")[0] in ("0", "0.00", "0,00")


def _link_name(v):
    """Name of a linked object (Profile is (obj, [subs]) in PartDesign; Base may be a bare object)."""
    if isinstance(v, (list, tuple)):
        v = v[0] if v else None
    return getattr(v, "Name", None)


def _is_origin(obj):
    if obj.TypeId in ORIGIN_TYPES[:1]:
        return True
    return obj.TypeId in ORIGIN_TYPES and any(
        getattr(p, "TypeId", "") == "App::Origin" for p in getattr(obj, "InList", []) or [])


def _round(v):
    if isinstance(v, float):
        return round(v, 3)
    if isinstance(v, list):
        return [_round(x) for x in v]
    return v


def _shape(obj):
    """The sketch's elements in sketch coordinates (mm), so the guide knows where things are."""
    from .snapshot import geometry_record
    out = []
    for i, geo in enumerate(getattr(obj, "Geometry", []) or []):
        if len(out) >= MAX_SHAPE:
            break
        try:
            construction = bool(obj.getConstruction(i))
        except Exception:
            construction = False
        rec = geometry_record("g%d" % i, geo, construction)
        if rec["kind"] == "unknown":
            item = {"kind": str(rec["params"].get("native", "unknown")).lower()}
        else:
            item = dict({"kind": rec["kind"]}, **{k: _round(v) for k, v in rec["params"].items()})
        if construction:
            item["construction"] = True
        out.append(item)
    return out


def _sketch_props(obj):
    out = {"geometry": len(getattr(obj, "Geometry", []) or []),
           "constraints": len(getattr(obj, "Constraints", []) or [])}
    dof = getattr(obj, "DoF", None)
    if isinstance(dof, int) and not isinstance(dof, bool):
        out["dof"] = dof
    fc = getattr(obj, "FullyConstrained", None)
    if isinstance(fc, bool):
        out["fully_constrained"] = fc
    named = {}
    for c in getattr(obj, "Constraints", []) or []:
        if getattr(c, "Name", "") and isinstance(getattr(c, "Value", None), (int, float)):
            named[c.Name] = round(float(c.Value), 4)
    if named:
        out["named"] = named
    support = getattr(obj, "AttachmentSupport", None) or getattr(obj, "Support", None)
    on = _link_name(support[0] if isinstance(support, (list, tuple)) and support else support)
    if on:
        out["on"] = on
    try:
        shape = _shape(obj)
    except Exception:
        shape = []
    if shape:
        out["shape"] = shape
    return out


def describe_object(obj):
    parent = None
    try:
        group = obj.getParentGeoFeatureGroup()
        parent = group.Name if group is not None else None
    except Exception:
        pass
    props = {}
    if obj.TypeId == "Sketcher::SketchObject":
        props.update(_sketch_props(obj))
    else:
        for name in DIMENSIONS + FLAGS:
            if hasattr(obj, name):
                value = _quantity(getattr(obj, name))
                if not _uninformative(value):
                    props[name] = value
        if props.get("Type") != "TwoLengths":
            props.pop("Length2", None)
        for name in LINKS:
            linked = _link_name(getattr(obj, name, None))
            if linked:
                props[name] = linked
        if obj.TypeId == "PartDesign::Body":
            props["features"] = [o.Name for o in getattr(obj, "Group", []) or [] if not _is_origin(o)]
            tip = getattr(obj, "Tip", None)
            if tip is not None:
                props["tip"] = tip.Name
    state = getattr(obj, "State", []) or []
    return {"name": obj.Name, "label": getattr(obj, "Label", obj.Name), "type": obj.TypeId,
            "parent": parent, "props": props,
            "error": any(s in ("Invalid", "Error") for s in state)}


def describe_document(doc, limit=MAX_OBJECTS):
    objects = [o for o in doc.Objects if not _is_origin(o)]
    return {"name": doc.Name, "label": getattr(doc, "Label", doc.Name),
            "file": getattr(doc, "FileName", "") or "", "truncated": len(objects) > limit,
            "objects": [describe_object(o) for o in objects[:limit]]}


def read():
    """The whole state, read on the GUI thread."""
    import FreeCAD
    import FreeCADGui as Gui
    state = {"workbench": "", "active_document": None, "edit": None, "selection": [], "documents": []}
    try:
        state["workbench"] = Gui.activeWorkbench().name()
    except Exception:
        pass
    active = FreeCAD.ActiveDocument
    state["active_document"] = active.Name if active is not None else None
    for doc in FreeCAD.listDocuments().values():
        try:
            state["documents"].append(describe_document(doc))
        except Exception:
            state["documents"].append({"name": doc.Name, "label": doc.Name, "file": "", "truncated": True,
                                       "objects": []})
    try:
        vp = Gui.ActiveDocument.getInEdit() if Gui.ActiveDocument else None
        if vp is not None:
            obj = vp.Object
            state["edit"] = {"document": obj.Document.Name, "object": obj.Name, "type": obj.TypeId}
    except Exception:
        pass
    try:
        from .taskpanel import describe as describe_panel
        panel = describe_panel(Gui.getMainWindow())
        if panel:
            state["task_panel"] = panel
    except Exception:
        pass
    try:
        for sel in Gui.Selection.getSelectionEx("*", 0)[:MAX_SELECTION]:
            subs = list(sel.SubElementNames) or [""]
            for sub in subs:
                state["selection"].append(".".join(p for p in (sel.DocumentName, sel.ObjectName, sub) if p))
        state["selection"] = state["selection"][:MAX_SELECTION]
    except Exception:
        pass
    return state


class StatePublisher:
    """Sends the CAD state when APEX connects and, throttled, after the user changes something.

    schedule(ms, fn) runs fn later on the GUI thread; read() returns the state; send(message) queues
    it for APEX. A state equal to the last one sent is not sent again.
    """

    def __init__(self, send, schedule, read=read, throttle_ms=600):
        self._send = send
        self._schedule = schedule
        self._read = read
        self.throttle_ms = throttle_ms
        self._armed = False
        self._reason = "change"
        self._last = None

    def changed(self):
        if not self._armed:
            self._armed = True
            self._schedule(self.throttle_ms, self._flush)

    def reconnected(self):
        """APEX (re)connected: it knows nothing yet, so send everything even if unchanged."""
        self._last = None
        self._reason = "connect"
        if not self._armed:
            self._armed = True
            self._schedule(0, self._flush)

    def _flush(self):
        self._armed = False
        reason, self._reason = self._reason, "change"
        try:
            state = self._read()
        except Exception:
            log.warning("could not read the CAD state; will try again on the next change", exc_info=True)
            return
        if state == self._last:
            return
        self._last = state
        self._send({"op": "cad_state", "reason": reason, "state": state})
        log.debug("CAD state sent (%s): %d documents, workbench %s", reason, len(state.get("documents") or []),
                  state.get("workbench") or "?")
