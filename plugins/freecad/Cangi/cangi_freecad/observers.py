import logging

log = logging.getLogger("cangi.observers")

SKETCH = "Sketcher::SketchObject"
SKETCH_PROPS = ("Constraints", "Geometry")
WATCHED_PROPS = ("Constraints", "Geometry", "ExpressionEngine", "Placement")


def plain(v, depth=0):
    if v is None or isinstance(v, (bool, int, float, str)):
        return v
    if depth > 2:
        return str(v)
    if isinstance(v, (list, tuple)):
        return [plain(x, depth + 1) for x in v[:50]]
    if isinstance(v, dict):
        return {str(k): plain(x, depth + 1) for k, x in v.items()}
    if hasattr(v, "x") and hasattr(v, "y"):
        return [v.x, v.y, getattr(v, "z", 0.0)]
    return str(v)


def sketch_state(obj):
    return {
        "constraint_count": len(obj.Constraints),
        "geometry_count": len(obj.Geometry),
        "fully_constrained": getattr(obj, "FullyConstrained", None),
        "constraints": [
            {"type": c.Type, "name": c.Name, "first": c.First, "second": c.Second, "value": c.Value}
            for c in obj.Constraints],
    }


def context():
    try:
        import FreeCADGui as Gui
        vp = Gui.ActiveDocument.getInEdit() if Gui.ActiveDocument else None
        if vp is not None and vp.Object.TypeId == SKETCH:
            return "sketch_edit"
        return Gui.activeWorkbench().name().lower()
    except Exception:
        return ""


class DocObserver:
    """emit(kind, entity_id, entity_type, props=None)

    Optional diagnostic hooks: watcher.mark(sketch, cause), watcher.mark_document(doc, cause),
    watcher.closed(document_name, sketch_name_or_None), watcher.activated(doc).
    """

    def __init__(self, emit, on_activate=None, watcher=None):
        self.emit = emit
        self.on_activate = on_activate
        self.watcher = watcher
        self._last = {}

    def _watch(self, method, *args):
        if self.watcher is not None:
            try:
                getattr(self.watcher, method)(*args)
            except Exception:
                log.exception("sketch watcher %s failed", method)

    def slotCreatedDocument(self, doc):
        self.emit("slotCreatedDocument", doc.Name, "document")

    def slotDeletedDocument(self, doc):
        self.emit("slotDeletedDocument", doc.Name, "document")
        self._watch("closed", doc.Name, None)

    def slotActivatedDocument(self, doc):
        self.emit("slotActivatedDocument", doc.Name, "document")
        self._watch("activated", doc)
        if self.on_activate:
            self.on_activate()

    def slotUndoDocument(self, doc):
        self._watch("mark_document", doc, "undo")

    def slotRedoDocument(self, doc):
        self._watch("mark_document", doc, "redo")

    def slotRecomputedObject(self, obj):
        if obj.TypeId == SKETCH:
            self._watch("mark", obj, "commit")

    def slotCreatedObject(self, obj):
        self.emit("slotCreatedObject", obj.Name, obj.TypeId)

    def slotDeletedObject(self, obj):
        for key in [k for k in self._last if k[0] == obj.Name]:
            del self._last[key]
        self.emit("slotDeletedObject", obj.Name, obj.TypeId)
        doc = getattr(obj, "Document", None)
        if obj.TypeId == SKETCH and self.watcher is not None and doc is not None:
            self._watch("closed", doc.Name, obj.Name)

    def slotChangedObject(self, obj, prop):
        try:
            new = plain(getattr(obj, prop))
        except Exception:
            new = None
        key = (obj.Name, prop)
        old = self._last.get(key)
        self._last[key] = new
        props = {"property": prop, "old": old, "new": new}
        if obj.TypeId == SKETCH and prop in SKETCH_PROPS:
            try:
                props.update(sketch_state(obj))
            except Exception:
                pass
        self.emit("slotChangedObject", obj.Name, obj.TypeId, props)
        if obj.TypeId == SKETCH and prop in WATCHED_PROPS:
            self._watch("mark", obj, "commit")


class GuiDocObserver:
    """Edit mode entry and exit (FreeCADGui document observer).

    Sketches go to the watcher; on_change() is called for any object, so the CAD state follows edits."""

    def __init__(self, watcher, on_change=None, emit=None):
        """emit(kind, id, type, props): reports entering and leaving edit mode as events, so a guide
        step such as "open the sketch" can complete."""
        self.watcher = watcher
        self.on_change = on_change
        self.emit = emit

    def _edit(self, view_provider, entered):
        obj = getattr(view_provider, "Object", None)
        if obj is not None and obj.TypeId == SKETCH:
            self.watcher.edit_changed(obj, entered)
        if obj is not None and self.emit is not None:
            self.emit("slotInEdit" if entered else "slotResetEdit", obj.Name, obj.TypeId, {"edit": entered})
        if self.on_change is not None:
            self.on_change()

    def slotInEdit(self, view_provider):
        self._edit(view_provider, True)

    def slotResetEdit(self, view_provider):
        self._edit(view_provider, False)


class SelObserver:
    def __init__(self, emit):
        self.emit = emit

    def addSelection(self, doc, obj, sub, pos):
        self.emit("selection", obj, "", {"action": "add", "doc": doc, "sub": sub})

    def removeSelection(self, doc, obj, sub):
        self.emit("selection", obj, "", {"action": "remove", "doc": doc, "sub": sub})

    def clearSelection(self, doc):
        self.emit("selection", "", "", {"action": "clear", "doc": doc})
