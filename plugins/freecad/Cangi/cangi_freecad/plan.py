import math

IDLE = {"state": "idle", "text": ""}


def in_scope(payload, active):
    """Render-time check for routed steps (payload["scope"]).

    A routed step draws only in its own document and sketch, and only while its revision is not
    older than the plugin's latest revision of that sketch. Unrouted steps always draw.
    """
    route = payload.get("scope")
    if not route:
        return True
    if not active or route.get("document") != active.get("document") or route.get("sketch") != active.get("sketch"):
        return False
    have, want = active.get("revision"), route.get("revision")
    return have is None or want is None or want >= have


def plan(steps, active=None):
    """Reduce wire steps to what the HUD draws. Pure function.

    active is the edited sketch {"document", "sketch", "revision"} or None.
    """
    tool = None
    field = None
    markers = []
    regions = []
    lines = []
    finding = None
    intent = None
    chat = None
    hint = None
    message = None
    for s in sorted(steps, key=lambda s: -s.get("priority", 0)):
        p = s.get("payload", {})
        kind = s.get("kind")
        if not in_scope(p, active):
            continue
        if kind == "intent":
            intent = intent or p
            continue
        if kind == "chat":
            chat = chat or p
            continue
        if p.get("finding_id") and finding is None:
            finding = p["finding_id"]
        if kind == "field":
            field = field or p.get("label")
            continue
        if kind == "highlight" and tool is None and p.get("tool"):
            tool = (p["tool"], bool(p.get("subtle")))
        elif kind == "arrow" and p.get("world"):
            markers.append((tuple(p["world"]), p.get("text", "")))
        elif kind == "region" and p.get("center") and p.get("radius", 0) > 0:
            regions.append({"space": p.get("space", "world"), "center": tuple(p["center"]),
                            "radius": float(p["radius"]), "text": p.get("text", "")})
        elif kind == "panel":
            lines.extend(p.get("lines", []))
            if p.get("finding_id") and hint is None and p.get("lines"):
                ls = p["lines"]
                hint = {"title": ls[0], "text": " ".join(ls[1:]), "status": p.get("status", ""),
                        "finding_id": p["finding_id"]}
            elif p.get("action") and message is None and p.get("lines"):
                message = {"text": " ".join(p["lines"]), "action": p["action"]}
    return {"tool": tool, "field": field, "markers": markers, "regions": regions, "lines": lines, "finding": finding,
            "intent": intent, "chat": chat, "hint": hint, "message": message}


def circle_points(center, radius, n=48):
    """Closed polyline of n + 1 points around center in the XY plane."""
    cx, cy = center[0], center[1]
    cz = center[2] if len(center) > 2 else 0.0
    return [(cx + radius * math.cos(2 * math.pi * i / n),
             cy + radius * math.sin(2 * math.pi * i / n), cz) for i in range(n + 1)]


def status_text(status):
    state, text = status.get("state", "idle"), status.get("text", "")
    if state == "error":
        return "Error: " + text
    return text
