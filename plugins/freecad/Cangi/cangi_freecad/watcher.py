"""Turns FreeCAD callbacks into debounced, committed sketch snapshots and focus messages.

Intermediate callbacks only mark a sketch dirty. After a quiet period the newest state is
captured once; while the document has a pending transaction (the user is mid-command) capture
waits. The lookups that touch FreeCAD are injected so the logic is testable without it.
"""

# A cause other than "commit" is kept until the capture so undo, redo and edit changes are visible.
_PRIORITY = {"commit": 0, "activate": 1, "reconnect": 2, "edit_enter": 3, "edit_exit": 3,
             "undo": 4, "redo": 4, "check": 5}


class SketchWatcher:
    def __init__(self, tracker, schedule, resolve, pending_transaction, sketches_of, in_edit,
                 debounce_ms=250):
        """
        tracker              snapshot.SnapshotTracker
        schedule(ms, fn)     run fn later on the GUI thread
        resolve(doc, name)   the sketch object or None
        pending_transaction(doc) -> bool
        sketches_of(doc)     sketch objects of a document name
        in_edit()            (document name, sketch name) being edited, or None
        """
        self.tracker = tracker
        self._schedule = schedule
        self._resolve = resolve
        self._pending_tx = pending_transaction
        self._sketches_of = sketches_of
        self._in_edit = in_edit
        self.debounce_ms = debounce_ms
        self._pending = {}
        self._armed = False
        self._focus = None
        self.on_focus = None

    # ----- callbacks -----------------------------------------------------------------------

    def mark(self, sketch, cause="commit"):
        key = (sketch.Document.Name, sketch.Name)
        if _PRIORITY.get(cause, 0) >= _PRIORITY.get(self._pending.get(key), -1):
            self._pending[key] = cause
        self._arm()

    def mark_document(self, doc, cause):
        for sketch in self._sketches_of(doc.Name):
            self.mark(sketch, cause)

    def edit_changed(self, sketch, entered):
        self.mark(sketch, "edit_enter" if entered else "edit_exit")
        self.send_focus()

    def activated(self, doc):
        target = self._in_edit()
        if target and target[0] == doc.Name:
            sketch = self._resolve(*target)
            if sketch is not None:
                self.mark(sketch, "activate")
        self.send_focus()

    def closed(self, document, sketch=None):
        self._pending = {k: v for k, v in self._pending.items()
                         if not (k[0] == document and sketch in (None, k[1]))}
        self.tracker.closed(document, sketch)
        self.send_focus()

    def reconnected(self):
        self.tracker.reconnected()
        target = self._in_edit()
        if target:
            sketch = self._resolve(*target)
            if sketch is not None:
                self.mark(sketch, "reconnect")
        self._focus = None
        self.send_focus()

    def request_check(self):
        """User asked for a check: capture the edited sketch now, as a check."""
        target = self._in_edit()
        if not target:
            return False
        sketch = self._resolve(*target)
        if sketch is None:
            return False
        self.tracker.observe(sketch, target[0], "committed", "check")
        return True

    def flushed(self):
        """Hook for the HUD: a capture may change the latest revision used at render time."""
        if self.on_focus:
            self.on_focus()

    # ----- capture -------------------------------------------------------------------------

    def _arm(self):
        if not self._armed:
            self._armed = True
            self._schedule(self.debounce_ms, self.flush)

    def flush(self):
        self._armed = False
        waiting = {}
        for (doc, name), cause in sorted(self._pending.items()):
            sketch = self._resolve(doc, name)
            if sketch is None:
                continue
            if self._pending_tx(doc) and cause == "commit":
                waiting[(doc, name)] = cause
                continue
            self.tracker.observe(sketch, doc, "committed", cause)
        self._pending = waiting
        self.flushed()
        if waiting:
            self._arm()

    def send_focus(self):
        target = self._in_edit()
        focus = {"epoch": self.tracker.epoch, "document": target[0] if target else None,
                 "sketch": target[1] if target else None}
        if focus != self._focus:
            self._focus = focus
            self.tracker.send({"op": "focus", "scope": focus})
            if self.on_focus:
                self.on_focus()
