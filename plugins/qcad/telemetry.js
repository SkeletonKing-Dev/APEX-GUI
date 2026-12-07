// QCAD plugin. Emits JSONL events to cangi hub over TCP; receives overlay frames as JSON lines.
var HOST = "127.0.0.1";       // CANGI_HOST overrides
var PORT = 8765;              // CANGI_PORT overrides
var PLATFORM = "qcad";
var RECONNECT_MS = 1000;
var MAX_PENDING = 1000;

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

function cangiType(entity) {
    if (isNull(entity)) return "";
    var t = entity.getType();
    if (t === RS.EntityLine) return "line";
    if (t === RS.EntityCircle) return "circle";
    if (t === RS.EntityArc) return "arc";
    if (t === RS.EntityPoint) return "point";
    return "entity";
}

function cangiFrameLines(frame) {
    var steps = frame.steps.slice().sort(function (a, b) { return b.priority - a.priority; });
    var lines = [];
    for (var i = 0; i < steps.length; i++) {
        var p = steps[i].payload;
        if (steps[i].kind === "highlight" && p.tool) {
            lines.push("Next tool: " + p.tool);
        } else if (steps[i].kind === "arrow") {
            lines.push(p.text + " (" + p.world[0] + ", " + p.world[1] + ")");
        } else if (steps[i].kind === "panel") {
            lines = lines.concat(p.lines);
        }
    }
    return lines;
}

(function () {
    try {
        setupLog();
        if (envValue("CANGI_HOST")) HOST = envValue("CANGI_HOST");
        if (parseInt(envValue("CANGI_PORT"), 10) > 0) PORT = parseInt(envValue("CANGI_PORT"), 10);
        if (qApp.property("cangiInstalled") === true) { apexLog("DEBUG", "plugin", "already installed, not loading again"); return; }
        qApp.setProperty("cangiInstalled", true);

        var appWin = EAction.getMainWindow();

        // --- dock panel for overlay frames ---
        var label = new QLabel();
        label.wordWrap = true;
        label.margin = 8;
        var dock = new QDockWidget("Cangi", appWin);
        dock.objectName = "CangiPanel";
        dock.setWidget(label);
        appWin.addDockWidget(Qt.RightDockWidgetArea, dock);
        dock.hide();

        // --- TCP transport to the cangi hub ---
        // QCAD's QIODevice.write only accepts QByteArray (or a single char),
        // so every string must be wrapped before hitting the socket.
        var socket = new QTcpSocket(appWin);
        var connected = false;
        var pending = [];       // queued event lines while disconnected
        var rxbuf = "";         // partial-line accumulator
        var lastSeq = -1;

        function writeBytes(s) {
            socket.write(new QByteArray(s));
        }

        function send(obj) {
            obj.platform = PLATFORM;   // hub does raw.pop("platform")
            var line = JSON.stringify(obj) + "\n";
            if (!connected) {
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

        function handleFrame(frame) {
            if (!frame || !frame.steps) return;
            if (typeof frame.seq !== "undefined") {
                if (frame.seq === lastSeq) return;
                lastSeq = frame.seq;
            }
            var lines = cangiFrameLines(frame);
            label.text = lines.join("\n");
            if (lines.length > 0) dock.show(); else dock.hide();
        }

        // Report an unreachable APEX once, not on every retry (lines are queued for APEX meanwhile).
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
            apexLog("INFO", "socket", "connected to APEX at " + HOST + ":" + PORT + ", sending " + pending.length + " queued lines");
            var items = pending;
            pending = [];
            for (var i = 0; i < items.length; i++) writeBytes(items[i]);
            socket.flush();
        });

        socket.disconnected.connect(function () {
            connected = false;
            apexLog("INFO", "socket", "disconnected from APEX; retrying every " + RECONNECT_MS / 1000 + " s");
        });

        socket.readyRead.connect(function () {
            var chunk = socket.readAll();   // QByteArray
            rxbuf += String(chunk);         // yields raw bytes in QCAD 3.33
            var idx;
            while ((idx = rxbuf.indexOf("\n")) >= 0) {
                var line = rxbuf.substring(0, idx);
                rxbuf = rxbuf.substring(idx + 1);
                if (line.length === 0) continue;
                var frame;
                try { frame = JSON.parse(line); } catch (e) { apexLog("WARN", "socket", "bad frame: " + e); continue; }
                if (frame.op === "log_config") { applyLogConfig(frame); continue; }
                handleFrame(frame);
            }
        });

        function tryConnect() {
            if (connected) return;
            if (String(socket.state()) !== "UnconnectedState") return;

            socket.connectToHost(HOST, PORT);
        }

        var reconnect = new QTimer(appWin);
        reconnect.interval = RECONNECT_MS;
        reconnect.timeout.connect(tryConnect);
        reconnect.start();
        tryConnect();

        // --- transaction events -> hub ---
        var listener = new RTransactionListenerAdapter();
        appWin.addTransactionListener(listener);
        listener.transactionUpdated.connect(function (document, changes) {
            if (isNull(document) || isNull(changes)) {
                apexLog("DEBUG", "events", "transaction without changes, skipped");
                return;
            }
            var ts = new Date().getTime() * 1000000;
            var ids = changes.getAffectedObjects();
            if (isNull(ids) || ids.length === 0) return;

            for (var i = 0; i < ids.length; i++) {
                var props = {};
                var pcs = changes.getPropertyChanges(ids[i]);   // per-object overload
                if (pcs) {
                    for (var j = 0; j < pcs.length; j++) {
                        var pc = pcs[j];
                        var name = pc.getPropertyTypeId().getPropertyTitle();
                        props[name] = {
                            old: String(pc.getOldValue()),
                            "new": String(pc.getNewValue())
                        };
                    }
                }
                send({
                    ts: ts,
                    kind: "transactionUpdated",
                    id: String(ids[i]),
                    type: cangiType(document.queryEntityDirect(ids[i])),
                    props: props,
                    cmd: ""
                });
            }
        });

        apexLog("INFO", "plugin", "APEX plugin installed; log file " + (logState.file || "not writable"));
    } catch (e) {
        apexLog("ERROR", "plugin", "APEX plugin failed to install: " + e + (e.stack ? "\n" + e.stack : ""));
    }
})();