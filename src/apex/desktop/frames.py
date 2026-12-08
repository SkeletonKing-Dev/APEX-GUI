"""What the desktop window shows from an overlay frame. Pure, so it is unit-tested without Qt.

The CAD plugins draw the tool highlights and markers of a frame; the desktop app shows only the
brain's part: the intent in force, the current hint or a short message. Same rules as the FreeCAD
plugin's plan.py, which reads the same frames.
"""


def in_scope(payload, active):
    """A routed step (payload["scope"]) counts only for its own document and sketch, and only while its
    revision is not older than the latest one seen. Unrouted steps always count."""
    route = payload.get("scope")
    if not route:
        return True
    if not active or route.get("document") != active.get("document") or route.get("sketch") != active.get("sketch"):
        return False
    have, want = active.get("revision"), route.get("revision")
    return have is None or want is None or want >= have


def session_view(steps, active=None):
    """{"intent", "hint", "message"} from a frame's steps; active is the edited sketch or None."""
    intent = hint = message = None
    for step in sorted(steps, key=lambda s: -s.get("priority", 0)):
        payload = step.get("payload", {})
        if not in_scope(payload, active):
            continue
        kind = step.get("kind")
        if kind == "intent":
            intent = intent or payload
        elif kind == "panel" and payload.get("lines"):
            lines = payload["lines"]
            if payload.get("finding_id") and hint is None:
                hint = {"title": lines[0], "text": " ".join(lines[1:]), "status": payload.get("status", ""),
                        "finding_id": payload["finding_id"]}
            elif payload.get("action") and message is None:
                message = {"text": " ".join(lines), "action": payload["action"]}
    return {"intent": intent, "hint": hint, "message": message}


def status_text(status):
    state, text = status.get("state", "idle"), status.get("text", "")
    return "Error: " + text if state == "error" else text
