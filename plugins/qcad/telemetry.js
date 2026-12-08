// QCAD plugin for APEX. Talks to APEX over TCP as JSON lines:
//   to APEX:   events (entityCreated / transactionUpdated / entityDeleted), {"op": "cad_commands"} on connect,
//              {"op": "cad_state"} on connect and after changes, {"op": "guide"} from the APEX dock, logs;
//   from APEX: overlay frames (steps: chat, panel, highlight, region) and log_config.
// The APEX dock (right side) has the guide: ask box, the conversation, the current step and Back / Next /
// Stop / Clear. It mirrors the APEX dashboard and the desktop app.
var HOST = "127.0.0.1";       // CANGI_HOST overrides
var PORT = 8765;              // CANGI_PORT overrides
var PLATFORM = "qcad";
var RECONNECT_MS = 1000;
var MAX_PENDING = 1000;
var STATE_DELAY_MS = 400;     // cad_state is sent this long after the last change
var POLL_MS = 1000;           // the active drawing, tool and selection are checked this often
var MAX_ENTITIES = 150;       // entities per drawing sent with their geometry; the rest are counted
var TOOL_COLOR = "#ffc800";   // toolbar highlight, as the FreeCAD HUD (cangi_freecad/hud_colors.py)
var GEOMETRY_COLOR = "#2f7fe0";   // markers in the drawing
var HIGHLIGHT_STYLE = "border: 3px solid " + TOOL_COLOR + "; border-radius: 3px;";
var OVERLAY_ID = 47110;       // the drawing overlay this plugin owns
var MARKER_SEGMENTS = 64;     // circle markers are polylines (RPainterPath.addEllipse crashes QCAD 3.32)
var MIN_MARKER_FRACTION = 0.02;   // a marker is at least this share of the drawing's size
// Push-to-talk, as in the FreeCAD dock (cangi_freecad/mic.py): audio is recorded only while asked to, sent
// to APEX on this machine for transcription and not stored.
var VOICE_RATE = 16000;                       // mono signed 16-bit little-endian PCM
var VOICE_MAX_SECONDS = 20;
var VOICE_MIN_BYTES = VOICE_RATE / 2;         // a quarter of a second
var VOICE_SHORTCUT = "Alt+Space";             // unless the APEX app set another (voice/shortcut)
var RECORDERS = [
    ["parec", ["--raw", "--format=s16le", "--rate=" + VOICE_RATE, "--channels=1", "--latency-msec=50",
               "--process-time-msec=20"]],
    ["arecord", ["-q", "-t", "raw", "-f", "S16_LE", "-r", String(VOICE_RATE), "-c", "1"]]
];

// --- logging: same format as APEX (see cangi/logs.py) ---------------------------------------
//   2026-12-07 16:42:10.123 | WARN  | qcad/socket      | connection refused, retrying
// Written to qcad-plugin.log in the APEX log folder, printed to QCAD's terminal, and sent to APEX.
// Level: APEX_LOG_LEVEL ("DEBUG" or "INFO,qcad=DEBUG"), else what APEX sends on connect, else INFO.
var LOG_LEVELS = { DEBUG: 10, INFO: 20, WARN: 30, ERROR: 40 };
var LOG_FILE_BYTES = 1000000;
var LOG_FILE_COPIES = 3;
var logState = { level: 20, fromEnv: false, file: null, forward: null };

function envValue(name) {
    try { return String(QProcessEnvironment.systemEnvironment().value(name)); } catch (e) { return ""; }
}

function logDir() {
    var configured = envValue("APEX_LOG_DIR");
    if (configured) return configured;
    var home = QDir.homePath();
    var system = RS.getSystemId();
    if (system === "win") return (envValue("LOCALAPPDATA") || home + "/AppData/Local") + "/APEX-GUI/Logs";
    if (system === "osx") return home + "/Library/Logs/APEX-GUI";
    return (envValue("XDG_STATE_HOME") || home + "/.local/state") + "/apex-gui/logs";
}

// This plugin's level from a spec: "qcad=" entry, then "plugins=", then the bare default.
function levelFromSpec(spec) {
    var found = {};
    var parts = String(spec || "").split(",");
    for (var i = 0; i < parts.length; i++) {
        var part = parts[i].replace(/^\s+|\s+$/g, "");
        var eq = part.indexOf("=");
        var key = eq >= 0 ? part.substring(0, eq).replace(/\s+$/, "") : "";
        var name = (eq >= 0 ? part.substring(eq + 1) : part).replace(/^\s+|\s+$/g, "").toUpperCase();
        if (name === "WARNING") name = "WARN";
        if (LOG_LEVELS[name] !== undefined) found[key] = LOG_LEVELS[name];
    }
    var keys = [PLATFORM, "plugins", ""];
    for (var k = 0; k < keys.length; k++) if (found[keys[k]] !== undefined) return found[keys[k]];
    return null;
}

function pad(text, width) { text = String(text); while (text.length < width) text += " "; return text; }
function two(n) { return n < 10 ? "0" + n : String(n); }

function logTime(d, withDate) {
    var ms = d.getMilliseconds();
    var time = two(d.getHours()) + ":" + two(d.getMinutes()) + ":" + two(d.getSeconds()) + "." +
        (ms < 10 ? "00" : ms < 100 ? "0" : "") + ms;
    return withDate ? d.getFullYear() + "-" + two(d.getMonth() + 1) + "-" + two(d.getDate()) + " " + time : time;
}

function logLine(d, level, source, message, withDate) {
    var lines = String(message).split("\n");
    return logTime(d, withDate) + " | " + pad(level, 5) + " | " + pad(source, 16) + " | " + lines[0] +
        (lines.length > 1 ? "\n    " + lines.slice(1).join("\n    ") : "");
}

function rotateLog(path) {
    var info = new QFileInfo(path);
    if (!info.exists() || info.size() < LOG_FILE_BYTES) return;
    for (var i = LOG_FILE_COPIES - 1; i >= 1; i--) {
        if (QFile.exists(path + "." + (i + 1))) QFile.remove(path + "." + (i + 1));
        if (QFile.exists(path + "." + i)) QFile.rename(path + "." + i, path + "." + (i + 1));
    }
    if (QFile.exists(path + ".1")) QFile.remove(path + ".1");
    QFile.rename(path, path + ".1");
}

function writeLogFile(text) {
    if (!logState.file) return;
    try {
        rotateLog(logState.file);
        var f = new QFile(logState.file);
        if (f.open(new QIODevice.OpenMode(QIODevice.WriteOnly | QIODevice.Append | QIODevice.Text))) {
            f.write(new QByteArray(text + "\n"));
            f.close();
        }
    } catch (e) { /* never let logging break the plugin */ }
}

function apexLog(level, module, message) {
    if (LOG_LEVELS[level] < logState.level) return;
    var now = new Date();
    var source = PLATFORM + "/" + module;
    var shown = logLine(now, level, source, message, false);
    try { print(shown); } catch (e) { qDebug(shown); }   // print has no Qt "Debug:" prefix
    writeLogFile(logLine(now, level, source, message, true));
    if (logState.forward) {
        try {
            logState.forward({ op: "log", ts: now.getTime() * 1000000, level: level, source: source,
                               message: String(message) });
        } catch (e) { /* ignore */ }
    }
}

function setupLog() {
    var envLevel = levelFromSpec(envValue("APEX_LOG_LEVEL"));
    logState.fromEnv = envLevel !== null;
    if (envLevel !== null) logState.level = envLevel;
    try {
        var dir = logDir();
        if (new QDir().mkpath(dir)) logState.file = dir + "/qcad-plugin.log";
    } catch (e) { logState.file = null; }
}

// log_config from APEX: use its level unless APEX_LOG_LEVEL set one.
function applyLogConfig(frame) {
    if (logState.fromEnv || !frame.levels) return;
    var name = String(frame.levels[PLATFORM] || "").toUpperCase();
    if (LOG_LEVELS[name] === undefined || LOG_LEVELS[name] === logState.level) return;
    logState.level = LOG_LEVELS[name];
    apexLog("INFO", "plugin", "log level set by APEX: " + name);
}

// ----- drawing state ------------------------------------------------------------------------------

// Same text clean-up as tools/update_qcad_commands.py: "Line from &2 Points\tLI" -> "Line from 2 Points".
function cleanLabel(text) {
    return String(text || "").split("\t")[0].replace(/&/g, "").replace(/\s*\[[^\]]*\]$/, "")
        .replace(/(\.\.\.|…)$/, "").replace(/^\s+|\s+$/g, "");
}

function num(v) { return Math.round(Number(v) * 10000) / 10000; }
function pt(v) { return "(" + num(v.x) + ", " + num(v.y) + ")"; }
function deg(rad) { return num(rad * 180 / Math.PI); }

function cangiType(entity) {
    if (isNull(entity)) return "";
    if (isLineEntity(entity)) return "line";
    if (isCircleEntity(entity)) return "circle";
    if (isArcEntity(entity)) return "arc";
    if (isPolylineEntity(entity)) return "polyline";
    if (isEllipseEntity(entity)) return "ellipse";
    if (isPointEntity(entity)) return "point";
    if (isDimensionEntity(entity)) return "dimension";
    if (isHatchEntity(entity)) return "hatch";
    if (isTextEntity(entity)) return "text";
    if (isSplineEntity(entity)) return "spline";
    if (isBlockReferenceEntity(entity)) return "block";
    return "entity";
}

var TYPE_LABELS = { line: "Line", circle: "Circle", arc: "Arc", polyline: "Polyline", ellipse: "Ellipse",
                    point: "Point", dimension: "Dimension", hatch: "Hatch", text: "Text", spline: "Spline",
                    block: "Block", entity: "Entity" };

function entityLabel(type, id) { return (TYPE_LABELS[type] || "Entity") + " " + id; }

// Geometry as short text, for the guide's prompt and its change history.
function entityProps(e, type) {
    try {
        if (type === "line") return { from: pt(e.getStartPoint()), to: pt(e.getEndPoint()), length: num(e.getLength()),
                                      angle: deg(e.getAngle()) };
        if (type === "circle") return { center: pt(e.getCenter()), radius: num(e.getRadius()) };
        if (type === "arc") return { center: pt(e.getCenter()), radius: num(e.getRadius()),
                                     "start angle": deg(e.getStartAngle()), "end angle": deg(e.getEndAngle()) };
        if (type === "polyline") return { vertices: e.countVertices(), closed: e.isClosed(), length: num(e.getLength()) };
        if (type === "ellipse") return { center: pt(e.getCenter()), "major radius": num(e.getMajorRadius()),
                                         ratio: num(e.getRatio()) };
        if (type === "point") return { position: pt(e.getPosition()) };
        if (type === "dimension") return { value: num(e.getData().getMeasuredValue()) };
        if (type === "text") return { text: String(e.getPlainText()).substring(0, 60) };
        if (type === "hatch") return { pattern: String(e.getPatternName()) };
    } catch (x) { /* entity types differ between QCAD versions; the type alone is still useful */ }
    return {};
}

function drawingName(sub, di) {
    var file = String(di.getDocument().getFileName() || "");
    if (file) return String(new QFileInfo(file).fileName());
    return String(sub.windowTitle || "Untitled").replace(/\[\*\]/g, "").replace(/^\s+|\s+$/g, "");
}

function drawingState(sub, di) {
    var doc = di.getDocument();
    var name = drawingName(sub, di);
    var ids = doc.queryAllEntities(false, true);
    var objects = [];
    for (var i = 0; i < ids.length && objects.length < MAX_ENTITIES; i++) {
        var e = doc.queryEntityDirect(ids[i]);
        if (isNull(e)) continue;
        var type = cangiType(e);
        var layer = doc.queryLayerDirect(e.getLayerId());
        objects.push({ name: String(ids[i]), label: entityLabel(type, ids[i]), type: type,
                       layer: isNull(layer) ? "" : String(layer.getName()), props: entityProps(e, type) });
    }
    var layers = [];
    var layerIds = doc.queryAllLayers();
    for (var k = 0; k < layerIds.length; k++) {
        var l = doc.queryLayerDirect(layerIds[k]);
        if (!isNull(l)) layers.push(String(l.getName()));
    }
    layers.sort();
    var out = { name: name, label: name, units: String(RUnit.unitToSymbol(doc.getUnit())),
                current_layer: String(doc.getCurrentLayerName()), layers: layers, objects: objects,
                truncated: Math.max(0, ids.length - objects.length) };
    if (ids.length) {
        var box = doc.getBoundingBox();
        out.extent = pt(box.getMinimum()) + " to " + pt(box.getMaximum());
    }
    return out;
}

function currentTool(di) {
    if (isNull(di)) return "";
    var action = di.getCurrentAction();
    if (isNull(action)) return "";
    var gui = action.getGuiAction();
    return isNull(gui) ? "" : cleanLabel(gui.text);
}

function cadState(appWin) {
    var subs = appWin.getMdiArea().subWindowList();
    var active = appWin.getMdiArea().activeSubWindow();
    var activeDi = EAction.getDocumentInterface();
    var state = { application: "QCAD " + RSettings.getVersionString(), documents: [], selection: [],
                  active_document: null, tool: currentTool(activeDi) };
    for (var i = 0; i < subs.length; i++) {
        var di = subs[i].getDocumentInterface();
        if (isNull(di)) continue;
        var d = drawingState(subs[i], di);
        state.documents.push(d);
        if (subs[i] === active || (state.active_document === null && i === subs.length - 1)) state.active_document = d.name;
    }
    if (!isNull(activeDi)) {
        var doc = activeDi.getDocument();
        var sel = doc.querySelectedEntities();
        for (var s = 0; s < sel.length && s < 20; s++) state.selection.push(entityLabel(cangiType(doc.queryEntityDirect(sel[s])), sel[s]));
    }
    return state;
}

// Every tool QCAD has, by script class (the guide's ids), with QCAD's own labels.
function cadCommands() {
    var labels = {};
    var actions = RGuiAction.getActions();
    for (var i = 0; i < actions.length; i++) {
        var a = actions[i];
        try {
            var cls = String(a.getScriptClass() || "");
            if (!cls || !a.getScriptFile() || /ToolsPanelAction$|MenuAction$/.test(String(a.objectName))) continue;
            var label = cleanLabel(a.text);
            if (label) labels[cls] = label;
        } catch (x) { /* skip actions without a script */ }
    }
    return { op: "cad_commands", version: String(RSettings.getVersionString()), labels: labels, toolbar: {} };
}

// What a transaction did to each entity: created and deleted entities are in its status changes.
function transactionEvents(document, changes) {
    var out = [];
    var ids = changes.getAffectedObjects();
    if (isNull(ids)) return out;
    var status = {};
    try {
        var st = changes.getStatusChanges();
        for (var s = 0; s < st.length; s++) status[st[s]] = true;
    } catch (x) { /* older QCAD: everything is reported as modified */ }
    for (var i = 0; i < ids.length; i++) {
        var e = document.queryEntityDirect(ids[i]);
        if (isNull(e)) continue;                       // layers, blocks and other non-entities
        var kind = "transactionUpdated";
        if (status[ids[i]]) kind = e.isUndone() ? "entityDeleted" : "entityCreated";
        var props = {};
        var pcs = changes.getPropertyChanges(ids[i]);
        for (var j = 0; pcs && j < pcs.length; j++) {
            props[String(pcs[j].getPropertyTypeId().getPropertyTitle())] = {
                old: String(pcs[j].getOldValue()), "new": String(pcs[j].getNewValue()) };
        }
        if (kind === "transactionUpdated" && !pcs.length) continue;   // touched but unchanged
        out.push({ kind: kind, id: String(ids[i]), type: cangiType(e), props: props, cmd: "" });
    }
    return out;
}

// ----- guide conversation as HTML (same look as the FreeCAD dock, cangi_freecad/chatview.py) ----------

function esc(text) { return String(text).replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;"); }

var ORIGIN = { desktop: "you", dashboard: "dashboard", freecad: "you", autocad: "you", qcad: "you" };

function chatSteps(turn, active) {
    var live = active && active.turn === turn.id;
    var rows = [];
    var steps = turn.steps || [];
    for (var i = 0; i < steps.length; i++) {
        var text = esc(steps[i].instruction || "");
        if (live && i < active.index) text = "<span style='color:gray'>&#10003; " + text + "</span>";
        else if (live && i === active.index) text = "<b>&#9654; " + text + "</b>";
        if (live && (active.furthest === undefined || i <= active.furthest)) {
            text = "<a href='goto:" + i + "' style='text-decoration:none;color:inherit'>" + text + "</a>";
        }
        rows.push("<li>" + text + "</li>");
    }
    return "<ol style='margin-top:2px;margin-bottom:2px'>" + rows.join("") + "</ol>";
}

function chatHtml(state) {
    if (!state) return "<i style='color:gray'>Ask for help with a drawing. The plan appears here and on the dashboard.</i>";
    var parts = [];
    var turns = state.turns || [];
    for (var i = 0; i < turns.length; i++) {
        var t = turns[i];
        if (t.role === "user") {
            parts.push("<p style='margin:6px 0 2px 0'><span style='color:gray'>" + esc(ORIGIN[t.origin] || t.origin || "") +
                       ":</span> <b>" + esc(t.text || "") + "</b></p>");
        } else if (t.kind === "error") {
            parts.push("<p style='margin:2px 0;color:#c62828'>Error: " + esc(t.text || "") + "</p>");
        } else if (t.kind === "note") {
            parts.push("<p style='margin:2px 0;color:gray'><i>" + esc(t.text || "") + "</i></p>");
        } else {
            var cites = "";
            var sources = t.sources || [];
            if (sources.length) {
                var titles = [];
                for (var s = 0; s < sources.length; s++) titles.push(esc(sources[s].title || ""));
                cites = "<p style='margin:0;color:gray;font-size:small'>Sources: " + titles.join(" &middot; ") + "</p>";
            }
            parts.push("<p style='margin:2px 0 0 0'><u>" + esc(t.title || "Plan") + "</u></p>" + chatSteps(t, state.active) + cites);
        }
    }
    if ((state.status || {}).state === "thinking") parts.push("<p style='color:gray'><i>Thinking...</i></p>");
    return parts.length ? parts.join("") : chatHtml(null);
}

// Current step from a frame: the panel lines plus the tool to use and the area to look at.
function stepText(frame) {
    var lines = [];
    var tool = null;
    for (var i = 0; i < frame.steps.length; i++) {
        var p = frame.steps[i].payload || {};
        if (frame.steps[i].kind === "panel") lines = lines.concat(p.lines || []);
        else if (frame.steps[i].kind === "highlight" && p.tool) tool = p.tool;
    }
    return { lines: lines, tool: tool };
}

function findAction(id) {
    var actions = RGuiAction.getActions();
    for (var i = 0; i < actions.length; i++) if (String(actions[i].getScriptClass()) === id) return actions[i];
    return null;
}

function className(widget) { return String(widget.toString()).split("(")[0]; }

// "Draw > Circle" from the action's menu entry.
function menuPath(action) {
    var widgets = action.associatedWidgets();
    for (var i = 0; i < widgets.length; i++) {
        if (className(widgets[i]) !== "QMenu") continue;
        var path = [];
        for (var m = widgets[i]; !isNull(m) && className(m) === "QMenu"; m = m.parentWidget()) {
            if (m.title) path.unshift(cleanLabel(m.title));
        }
        return path.join(" > ");
    }
    return "";
}

// ----- HUD: toolbar highlights and markers in the drawing ------------------------------------------

var hud = { styled: [], view: null };

function restoreStyle(item) { try { item.widget.styleSheet = item.style; } catch (x) { /* widget gone */ } }

function styleWidget(widget) {
    for (var i = 0; i < hud.styled.length; i++) if (hud.styled[i].widget === widget) return;
    hud.styled.push({ widget: widget, style: String(widget.styleSheet || "") });
    widget.styleSheet = HIGHLIGHT_STYLE;
}

function clearHighlight() {
    for (var i = 0; i < hud.styled.length; i++) restoreStyle(hud.styled[i]);
    hud.styled = [];
}

// Outline every button of the tool, and the CAD toolbar group button (Circle, Modify...) that opens it.
// Returns where to find it, e.g. "Tool: Circle: Center, Radius. Where: CAD toolbar > Circle group,
// menu Draw > Circle, or type cr".
function highlightTool(appWin, id) {
    clearHighlight();
    var action = findAction(id);
    if (!action) return "Tool: " + id;
    var where = [];
    var widgets = action.associatedWidgets();
    for (var i = 0; i < widgets.length; i++) {
        var w = widgets[i];
        if (className(w).indexOf("ToolButton") < 0) continue;
        styleWidget(w);
        var parent = w.parentWidget();
        var panel = isNull(parent) ? "" : String(parent.objectName);
        if (/ToolsPanel$/.test(panel)) {
            var group = appWin.findChild(panel + "Button");
            if (!isNull(group)) {
                styleWidget(group);
                where.push("CAD toolbar (left) > " + panel.replace(/ToolsPanel$/, "") + " group");
            }
        }
    }
    var menu = menuPath(action);
    if (menu) where.push("menu " + menu);
    var commands = [];
    try { commands = action.getCommands(); } catch (x) {}
    if (commands.length) where.push("type " + commands[commands.length - 1]);
    var text = "Tool: " + cleanLabel(action.text);
    return where.length ? text + ". Where: " + where.join(", or ") : text;
}

function clearMarkers() {
    if (!hud.view) return;
    try { hud.view.clearOverlay(OVERLAY_ID); hud.view.regenerate(true); } catch (x) { /* view closed */ }
    hud.view = null;
}

function markerPath(center, radius) {
    var path = new RPainterPath();
    for (var s = 0; s <= MARKER_SEGMENTS; s++) {
        var a = 2 * Math.PI * s / MARKER_SEGMENTS;
        var v = new RVector(center.x + radius * Math.cos(a), center.y + radius * Math.sin(a));
        if (s === 0) path.moveTo(v); else path.lineTo(v);
    }
    var pen = new QPen(new QColor(GEOMETRY_COLOR));
    pen.setCosmetic(true);       // width in pixels at every zoom
    pen.setWidth(3);
    path.setPen(pen);
    return path;
}

// Circle and label at drawing coordinates: region {center, radius, text}; arrow {world, text}.
function showMarkers(markers) {
    clearMarkers();
    if (!markers.length) return;
    var di = EAction.getDocumentInterface();
    var view = isNull(di) ? null : di.getLastKnownViewWithFocus();
    if (isNull(view)) return;
    var doc = di.getDocument();
    var box = doc.getBoundingBox();
    var size = box.isValid() ? Math.max(box.getWidth(), box.getHeight()) : 0;
    var n = 1;
    for (var i = 0; i < markers.length; i++) {
        var m = markers[i];
        var center = new RVector(Number(m.center[0]) || 0, Number(m.center[1]) || 0);
        var radius = Math.max(Number(m.radius) || 0, size * MIN_MARKER_FRACTION, 1);
        view.addToOverlay(OVERLAY_ID, n++, RGraphicsSceneDrawable.createFromPainterPath(markerPath(center, radius), new RVector(0, 0)));
        if (m.text) {
            var height = radius * 0.4;
            var at = new RVector(center.x + radius * 0.8, center.y + radius * 0.8);
            var text = new RTextBasedData(at, at, height, 0, RS.VAlignBottom, RS.HAlignLeft, RS.LeftToRight, RS.Exact, 1,
                                          String(m.text), "Arial", false, false, 0, true);
            try { view.addToOverlay(OVERLAY_ID, n++, RGraphicsSceneDrawable.createFromText(text)); } catch (x) { /* label only in the dock */ }
        }
    }
    view.regenerate(true);
    hud.view = view;
}

// Regions in drawing coordinates; markers asked for in another space (a FreeCAD sketch) are left out.
function frameMarkers(frame) {
    var out = [];
    for (var i = 0; i < frame.steps.length; i++) {
        var p = frame.steps[i].payload || {};
        if (frame.steps[i].kind === "region" && p.center && (p.space || "world") === "world") {
            out.push({ center: p.center, radius: p.radius, text: p.text || "" });
        } else if (frame.steps[i].kind === "arrow" && p.world) {
            out.push({ center: p.world, radius: 0, text: p.text || "" });
        }
    }
    return out;
}

// ----- voice -------------------------------------------------------------------------------------

function findProgram(name) {
    var windows = RS.getSystemId() === "win";
    var dirs = envValue("PATH").split(windows ? ";" : ":");
    dirs.unshift(String(QCoreApplication.applicationDirPath()));
    for (var i = 0; i < dirs.length; i++) {
        if (dirs[i] && QFile.exists(dirs[i] + "/" + name)) return dirs[i] + "/" + name;
    }
    return "";
}

// [program, arguments] of the recorder to use, or null: apex-record.exe on Windows (shipped with the APEX
// plugins), else parec (PulseAudio / PipeWire) or arecord (ALSA).
function findRecorder() {
    if (RS.getSystemId() === "win") {
        var bundled = findProgram("apex-record.exe");
        return bundled ? [bundled, []] : null;
    }
    for (var i = 0; i < RECORDERS.length; i++) {
        var path = findProgram(RECORDERS[i][0]);
        if (path) return [path, RECORDERS[i][1]];
    }
    return null;
}

// The push-to-talk shortcut set in the APEX desktop app's Voice settings, else Alt+Space.
function voiceShortcut() {
    try {
        var value = String(new QSettings("APEX", "APEX-GUI").value("voice/shortcut", VOICE_SHORTCUT));
        return value && value !== "undefined" ? value : VOICE_SHORTCUT;
    } catch (e) { return VOICE_SHORTCUT; }
}

// ----- plugin ------------------------------------------------------------------------------------

(function () {
    try {
        setupLog();
        if (envValue("CANGI_HOST")) HOST = envValue("CANGI_HOST");
        if (parseInt(envValue("CANGI_PORT"), 10) > 0) PORT = parseInt(envValue("CANGI_PORT"), 10);
        if (qApp.property("cangiInstalled") === true) { apexLog("DEBUG", "plugin", "already installed, not loading again"); return; }
        qApp.setProperty("cangiInstalled", true);

        var appWin = EAction.getMainWindow();
        var socket = new QTcpSocket(appWin);
        var connected = false;
        var pending = [];       // queued lines while disconnected
        var rxbuf = "";         // partial-line accumulator
        var lastSeq = -1;

        // --- the APEX dock ---
        var panel = new QWidget();
        var layout = new QVBoxLayout();
        var status = new QLabel();
        status.wordWrap = true;
        var chat = new QTextBrowser();
        chat.objectName = "ApexChat";
        chat.openLinks = false;
        var step = new QLabel();
        step.wordWrap = true;
        step.objectName = "ApexStep";
        step.styleSheet = "QLabel#ApexStep { background: #eaf2ff; color: #10302e; padding: 6px; border-radius: 4px; }";
        step.hide();
        var nav = new QHBoxLayout();
        var buttons = {};
        var names = ["Back", "Next", "Stop", "Clear"];
        for (var b = 0; b < names.length; b++) {
            buttons[names[b]] = new QPushButton(names[b]);
            buttons[names[b]].objectName = "Apex" + names[b];
            nav.addWidget(buttons[names[b]], 0, 0);
        }
        var askRow = new QHBoxLayout();
        var askBox = new QLineEdit();
        askBox.objectName = "ApexAsk";
        askBox.placeholderText = "Ask APEX, e.g. draw an 80 by 50 plate with a centred hole";
        var askButton = new QPushButton("Ask");
        askButton.objectName = "ApexAskButton";
        var shortcut = voiceShortcut();
        var voiceButton = new QPushButton("Hold to Ask");
        voiceButton.objectName = "ApexVoice";
        voiceButton.toolTip = "Hold while you speak (up to " + VOICE_MAX_SECONDS + " s), release to ask. " +
            "Or press " + shortcut + " to start and again to ask. Transcribed by APEX on this computer.";
        askRow.addWidget(askBox, 1, 0);
        askRow.addWidget(askButton, 0, 0);
        askRow.addWidget(voiceButton, 0, 0);
        layout.addWidget(status, 0, 0);
        layout.addWidget(chat, 1, 0);
        layout.addWidget(step, 0, 0);
        layout.addLayout(nav);
        layout.addLayout(askRow);
        panel.setLayout(layout);
        var dock = new QDockWidget("APEX", appWin);
        dock.objectName = "ApexDock";
        dock.setWidget(panel);
        appWin.addDockWidget(Qt.RightDockWidgetArea, dock);
        chat.setHtml(chatHtml(null));

        var hasPlan = false;
        function updateControls() {
            askButton.enabled = connected;
            askBox.enabled = connected;
            buttons.Back.enabled = connected && hasPlan;
            buttons.Next.enabled = connected && hasPlan;
            buttons.Stop.enabled = connected && hasPlan;
            buttons.Clear.enabled = connected;
            voiceButton.enabled = connected && (recorder !== null || recording());
            if (!connected) status.text = "APEX is not running; connecting to " + HOST + ":" + PORT + "...";
        }
        // --- push-to-talk ---
        var recorder = findRecorder();
        var rec = { proc: null, pcm: null, submit: false, cancelled: false };
        var recLimit = new QTimer(appWin);
        recLimit.singleShot = true;
        recLimit.interval = VOICE_MAX_SECONDS * 1000;
        function recording() { return rec.proc !== null; }

        function voiceStatus(text) { status.text = text; }

        function recordingDone() {
            var proc = rec.proc;
            rec.proc = null;
            recLimit.stop();
            voiceButton.text = "Hold to Ask";
            rec.pcm.append(proc.readAllStandardOutput());
            var pcm = rec.pcm.left(Math.min(rec.pcm.length(), VOICE_RATE * 2 * VOICE_MAX_SECONDS));
            if (pcm.length() % 2) pcm = pcm.left(pcm.length() - 1);
            var errors = String(proc.readAllStandardError()).replace(/\s+$/, "");
            rec.pcm = null;
            updateControls();
            if (rec.cancelled) return;
            if (!rec.submit) {
                var lines = errors.split("\n");
                voiceStatus("Microphone recording ended. " + (errors ? lines[lines.length - 1] : "Check the input device."));
                apexLog("WARN", "voice", "recorder stopped by itself: " + (errors || "no message"));
            } else if (pcm.length() < VOICE_MIN_BYTES) {
                voiceStatus("Too short: hold the button (or record until you press " + shortcut + " again) while you speak.");
            } else if (connected) {
                send({ op: "guide", action: "ask_audio", audio: String(pcm.toBase64()) }, true);
                voiceStatus("Sending recording for local transcription...");
                apexLog("DEBUG", "voice", "sent " + pcm.length() + " bytes of audio");
            } else {
                voiceStatus("APEX is not connected; the recording was not sent.");
            }
        }

        function startRecording() {
            if (!connected || recording()) return;
            if (recorder === null) { voiceStatus("Voice needs a recorder: install pulseaudio-utils (parec) or alsa-utils (arecord)."); return; }
            var proc = new QProcess(appWin);
            var env = QProcessEnvironment.systemEnvironment();
            env.remove("LD_LIBRARY_PATH");          // QCAD's own libraries are not the recorder's
            proc.setProcessEnvironment(env);
            rec = { proc: proc, pcm: new QByteArray(), submit: false, cancelled: false };
            proc.readyReadStandardOutput.connect(function () { if (rec.proc === proc) rec.pcm.append(proc.readAllStandardOutput()); });
            proc["finished(int,QProcess::ExitStatus)"].connect(function () { if (rec.proc === proc) recordingDone(); });
            proc.start(recorder[0], recorder[1]);
            if (!proc.waitForStarted(3000)) {
                rec.proc = null;
                voiceStatus("Could not start the microphone recorder (" + recorder[0] + ").");
                return;
            }
            recLimit.start();
            voiceButton.text = "Listening...";
            voiceStatus("Listening... release to ask, or press " + shortcut + " again.");
        }

        function stopRecording(submit) {
            if (!recording()) return;
            rec.submit = submit;
            rec.cancelled = !submit;
            rec.proc.kill();
        }

        recLimit.timeout.connect(function () { stopRecording(true); });
        voiceButton.pressed.connect(startRecording);
        voiceButton.released.connect(function () { stopRecording(true); });
        // QCAD scripts see a shortcut's press but not its release, so the shortcut starts and then sends.
        var voiceAction = new QAction("APEX: ask by voice", appWin);
        voiceAction.shortcut = new QKeySequence(shortcut);
        voiceAction.shortcutContext = Qt.ApplicationShortcut;
        voiceAction.autoRepeat = false;           // holding the keys must not start and stop again
        voiceAction.triggered.connect(function () { if (recording()) stopRecording(true); else startRecording(); });
        appWin.addAction(voiceAction);
        var taken = RGuiAction.getActions();
        for (var t = 0; t < taken.length; t++) {
            if (taken[t] !== voiceAction && String(taken[t].shortcut.toString()) === String(voiceAction.shortcut.toString())) {
                apexLog("WARN", "voice", shortcut + " is also QCAD's shortcut for " + cleanLabel(taken[t].text) +
                        "; neither works. Choose another voice shortcut in the APEX app (Voice settings).");
            }
        }

        updateControls();

        // --- TCP transport ---
        // QCAD's QIODevice.write only accepts QByteArray, so every string is wrapped first.
        function writeBytes(s) { socket.write(new QByteArray(s)); }

        function send(obj, transient) {
            obj.platform = PLATFORM;
            var line = JSON.stringify(obj) + "\n";
            if (!connected) {
                if (transient) return;                     // a click while APEX is away means nothing later
                if (pending.length >= MAX_PENDING) pending.shift();
                pending.push(line);
                return;
            }
            try {
                writeBytes(line);
                socket.flush();
            } catch (e) {
                logState.forward = null;          // do not log the failure through the same socket
                apexLog("ERROR", "socket", "write failed: " + e);
                logState.forward = send;
            }
        }
        logState.forward = send;

        function guide(action, extra) {
            var msg = { op: "guide", action: action };
            for (var k in extra) msg[k] = extra[k];
            send(msg, true);
        }

        function ask() {
            var text = String(askBox.text).replace(/^\s+|\s+$/g, "");
            if (!text) return;
            askBox.text = "";
            guide("ask", { text: text });
        }
        askButton.clicked.connect(ask);
        askBox.returnPressed.connect(ask);
        buttons.Back.clicked.connect(function () { guide("back"); });
        buttons.Next.clicked.connect(function () { guide("next"); });
        buttons.Stop.clicked.connect(function () { guide("stop"); });
        buttons.Clear.clicked.connect(function () { guide("clear"); });
        chat.anchorClicked.connect(function (url) {
            var m = /^goto:(\d+)$/.exec(String(url.toString()));
            if (m) guide("goto", { index: parseInt(m[1], 10) });
        });

        function handleFrame(frame) {
            if (!frame || !frame.steps) return;
            if (typeof frame.seq !== "undefined") {
                if (frame.seq === lastSeq) return;
                lastSeq = frame.seq;
            }
            var chatState = null;
            for (var i = 0; i < frame.steps.length; i++) if (frame.steps[i].kind === "chat") chatState = frame.steps[i].payload;
            chat.setHtml(chatHtml(chatState));
            chat.verticalScrollBar().value = chat.verticalScrollBar().maximum;
            var st = (chatState && chatState.status) || {};
            status.text = st.text ? String(st.text) : (chatState && chatState.backend ? "Model: " + chatState.backend : "");
            hasPlan = !!(chatState && chatState.active);
            var current = stepText(frame);
            var hint = "";
            try { if (current.tool) hint = highlightTool(appWin, current.tool); else clearHighlight(); } catch (e) {
                apexLog("WARN", "hud", "could not highlight " + current.tool + ": " + e);
            }
            try { showMarkers(frameMarkers(frame)); } catch (e) { apexLog("WARN", "hud", "could not mark the drawing: " + e); }
            if (current.lines.length) {
                step.text = esc(current.lines[0]) + "<br><b>" + esc(current.lines.slice(1).join(" ")) + "</b>" +
                    (hint ? "<br><span style='color:#4d646c'>" + esc(hint) + "</span>" : "");
                step.show();
            } else {
                step.hide();
            }
            dock.show();
            updateControls();
        }

        // --- cad_state: on connect, after changes, and when the drawing, tool or selection changes ---
        var stateTimer = new QTimer(appWin);
        stateTimer.singleShot = true;
        stateTimer.interval = STATE_DELAY_MS;
        var stateReason = "change";
        function sendState() {
            try {
                send({ op: "cad_state", reason: stateReason, state: cadState(appWin) });
            } catch (e) {
                apexLog("WARN", "state", "could not read the drawing: " + e);
            }
            stateReason = "change";
        }
        stateTimer.timeout.connect(sendState);
        function scheduleState() { if (connected) stateTimer.start(); }

        var lastLook = "";
        var poll = new QTimer(appWin);
        poll.interval = POLL_MS;
        poll.timeout.connect(function () {
            if (!connected) return;
            try {
                var di = EAction.getDocumentInterface();
                var active = appWin.getMdiArea().activeSubWindow();
                var look = [appWin.getMdiArea().subWindowList().length, isNull(active) ? "" : String(active.windowTitle),
                            currentTool(di), isNull(di) ? "" : di.getDocument().querySelectedEntities().join(",")].join("|");
                if (look !== lastLook) { lastLook = look; scheduleState(); }
            } catch (e) { /* the window is closing */ }
        });
        poll.start();

        // Report an unreachable APEX once, not on every retry.
        var downReported = false;
        function socketError(e) {
            if (downReported) return;
            downReported = true;
            apexLog("INFO", "socket", "APEX not reachable at " + HOST + ":" + PORT + " (" + e + "); retrying every " +
                RECONNECT_MS / 1000 + " s");
        }
        try { socket.errorOccurred.connect(socketError); } catch (x) {}
        try { socket.error.connect(socketError); } catch (x) {}

        socket.connected.connect(function () {
            connected = true;
            downReported = false;
            status.text = "Connected to APEX.";
            updateControls();
            apexLog("INFO", "socket", "connected to APEX at " + HOST + ":" + PORT + ", sending " + pending.length + " queued lines");
            var items = pending;
            pending = [];
            for (var i = 0; i < items.length; i++) writeBytes(items[i]);
            socket.flush();
            send(cadCommands());
            stateReason = "connect";
            sendState();
        });

        socket.disconnected.connect(function () {
            connected = false;
            stopRecording(false);
            clearHighlight();               // nothing stale on screen while APEX is away
            clearMarkers();
            updateControls();
            apexLog("INFO", "socket", "disconnected from APEX; retrying every " + RECONNECT_MS / 1000 + " s");
        });

        socket.readyRead.connect(function () {
            rxbuf += String(socket.readAll());
            var idx;
            while ((idx = rxbuf.indexOf("\n")) >= 0) {
                var line = rxbuf.substring(0, idx);
                rxbuf = rxbuf.substring(idx + 1);
                if (line.length === 0) continue;
                var frame;
                try { frame = JSON.parse(line); } catch (e) { apexLog("WARN", "socket", "bad frame: " + e); continue; }
                if (frame.op === "log_config") { applyLogConfig(frame); continue; }
                try { handleFrame(frame); } catch (e) { apexLog("WARN", "dock", "could not show the frame: " + e); }
            }
        });

        function tryConnect() {
            if (connected || String(socket.state()) !== "UnconnectedState") return;
            socket.connectToHost(HOST, PORT);
        }
        var reconnect = new QTimer(appWin);
        reconnect.interval = RECONNECT_MS;
        reconnect.timeout.connect(tryConnect);
        reconnect.start();
        tryConnect();

        // --- transaction events -> APEX (QCAD delivers them after the change, queued) ---
        var listener = new RTransactionListenerAdapter();
        appWin.addTransactionListener(listener);
        listener.transactionUpdated.connect(function (document, changes) {
            if (isNull(document) || isNull(changes)) return;
            var ts = new Date().getTime() * 1000000;
            var events = transactionEvents(document, changes);
            for (var i = 0; i < events.length; i++) {
                events[i].ts = ts;
                send(events[i]);
            }
            scheduleState();
        });

        apexLog("INFO", "plugin", "APEX plugin installed; log file " + (logState.file || "not writable"));
    } catch (e) {
        apexLog("ERROR", "plugin", "APEX plugin failed to install: " + e + (e.stack ? "\n" + e.stack : ""));
    }
})();
