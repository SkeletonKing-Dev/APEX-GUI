"""Guide conversation as HTML for the dock's QTextBrowser. Pure, so it is unit-tested without Qt.

The state is the core's chat state (apex.guide.chat). Steps of the active plan link to
"goto:<index>", so clicking a step in FreeCAD jumps there in every UI.
"""
ORIGIN = {"desktop": "you", "dashboard": "dashboard", "freecad": "you", "autocad": "you", "qcad": "you"}


def _esc(text):
    return str(text).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def _steps(turn, active, link_color):
    live = active is not None and active.get("turn") == turn.get("id")
    rows = []
    for i, step in enumerate(turn.get("steps", [])):
        text = _esc(step.get("instruction", ""))
        if live and i < active["index"]:
            text = "<span style='color:gray'>&#10003; %s</span>" % text
        elif live and i == active["index"]:
            text = "<b>&#9654; %s</b>" % text
        if live and ("furthest" not in active or i <= active["furthest"]):
            text = "<a href='goto:%d' style='text-decoration:none;color:%s'>%s</a>" % (i, link_color, text)
        rows.append("<li>%s</li>" % text)
    return "<ol style='margin-top:2px;margin-bottom:2px'>%s</ol>" % "".join(rows)


def render(state, *, link_color="inherit", workspace=False, question_background="#eaf2ff"):
    """HTML for the conversation (empty-state text when there is none)."""
    if not state and not workspace:
        return "<i style='color:gray'>Ask for help with a CAD task. The plan appears here and on the dashboard.</i>"
    state = state or {}
    active = state.get("active")
    parts = []
    for turn in state.get("turns", []):
        if turn.get("role") == "user":
            who = ORIGIN.get(turn.get("origin"), turn.get("origin", ""))
            if workspace:
                parts.append("<p style='margin:18px 0 3px 0;color:#0e5753'><b>%s</b></p>"
                             "<p style='background:%s;color:#10302e;margin:0 0 14px 0'>&nbsp; %s &nbsp;</p>"
                             % (_esc(who.capitalize()), question_background, _esc(turn.get("text", ""))))
                continue
            parts.append("<p style='margin:6px 0 2px 0'><span style='color:gray'>%s:</span> <b>%s</b></p>"
                         % (_esc(who), _esc(turn.get("text", ""))))
        elif turn.get("kind") == "error":
            parts.append("<p style='margin:2px 0;color:#c62828'>Error: %s</p>" % _esc(turn.get("text", "")))
        elif turn.get("kind") == "note":
            parts.append("<p style='margin:2px 0;color:gray'><i>%s</i></p>" % _esc(turn.get("text", "")))
        else:
            sources = turn.get("sources") or []
            cites = ""
            if sources:
                cites = "<p style='margin:0;color:gray;font-size:small'>Sources: %s</p>" % " &middot; ".join(
                    _esc(s.get("title", "")) for s in sources)
            if workspace:
                parts.append("<p style='margin:14px 0 4px 0;color:#0e5753'><b>APEX GUIDE</b></p>"
                             "<p style='margin:4px 0 10px 0;font-size:12pt'><b>%s</b></p>%s%s"
                             % (_esc(turn.get("title", "Plan")), _steps(turn, active, link_color), cites))
                continue
            parts.append("<p style='margin:2px 0 0 0'><u>%s</u></p>%s%s"
                         % (_esc(turn.get("title", "Plan")), _steps(turn, active, link_color), cites))
    if (state.get("status") or {}).get("state") == "thinking":
        parts.append("<p style='color:gray'><i>Thinking...</i></p>")
    if workspace and not parts:
        return ("<p style='margin:24px 0 8px 0;font-size:17pt'><b>What are you working on?</b></p>"
                "<p style='color:#4d646c'>Choose an example above or describe your own CAD goal.</p>")
    return "".join(parts) or render(None)


def current_step(state):
    """(header, instruction) of the active step, or None."""
    active = (state or {}).get("active")
    if not active:
        return None
    turn = next((t for t in state.get("turns", []) if t.get("id") == active.get("turn")), None)
    if not turn or active["index"] >= len(turn.get("steps", [])):
        return None
    return ("Step %d of %d · %s" % (active["index"] + 1, active["total"], active.get("title", "")),
            turn["steps"][active["index"]].get("instruction", ""))


def goto_index(url):
    """Step index from a 'goto:<n>' link, else None."""
    url = str(url)
    if url.startswith("goto:"):
        try:
            return int(url[5:])
        except ValueError:
            return None
    return None
