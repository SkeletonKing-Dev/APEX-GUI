using System;
using System.Collections.Generic;
using System.Text.Json;
using Autodesk.AutoCAD.ApplicationServices;
using Autodesk.AutoCAD.DatabaseServices;
using Autodesk.AutoCAD.Runtime;
using AcApp = Autodesk.AutoCAD.ApplicationServices.Application;

[assembly: ExtensionApplication(typeof(Cangi.Plugin))]
[assembly: CommandClass(typeof(Cangi.Commands))]

namespace Cangi
{
    // AutoCAD plugin for APEX. Talks to APEX over TCP as JSON lines:
    //   to APEX:   events (ObjectAppended / ObjectModified / ObjectErased / ObjectUnerased, commands, documents),
    //              {"op": "cad_commands"} (the ribbon's commands) and {"op": "cad_state"} (the open drawings) on
    //              connect and after changes, {"op": "guide"} from the APEX dock (ask_audio: push-to-talk,
    //              Voice.cs), logs;
    //   from APEX: overlay frames (steps: chat, panel, highlight, arrow) and log_config.
    // The APEX palette (Dock.cs) has the guide: ask box, the conversation, the current step and Back / Next /
    // Stop / Clear. It mirrors the APEX dashboard, the desktop app and the FreeCAD and QCAD docks.
    public class Plugin : IExtensionApplication
    {
        const int StateDelayMs = 400;     // cad_state is sent this long after the last change
        const int PollMs = 1000;          // the drawings, command, selection and modes are checked this often
        const int TickMs = 200;

        internal static Plugin Current;

        readonly HashSet<Document> hookedDocs = new HashSet<Document>();
        readonly Dictionary<Document, Database> hookedDbs = new Dictionary<Document, Database>();
        Link link;
        Hud hud;
        Dock dock;
        Voice voice;
        System.Threading.SynchronizationContext ui;
        System.Windows.Forms.Timer timer;
        List<Ribbon.Button> buttons = new List<Ribbon.Button>();
        bool commandsSent, dirty;
        DateTime lastChange, lastPoll;
        string look = "";
        long lastSeq = -1;
        string host;
        int port;

        internal Dock DockPanel => EnsureDock();
        internal List<Ribbon.Button> Buttons => buttons;
        internal Hud HudLayer => hud;
        internal Voice VoiceInput { get { EnsureDock(); return voice; } }

        public void Initialize()
        {
            Log.Setup();
            try
            {
                Current = this;
                string host = Environment.GetEnvironmentVariable("CANGI_HOST") ?? "127.0.0.1";
                if (!int.TryParse(Environment.GetEnvironmentVariable("CANGI_PORT"), out int port)) port = 8765;

                ui = System.Threading.SynchronizationContext.Current ?? new System.Windows.Forms.WindowsFormsSynchronizationContext();
                Log.CommandLine = text => ui.Post(_ => Ribbon.Message(text), null);
                hud = new Hud();
                this.host = host;
                this.port = port;
                AcApp.Idle += CreateDockWhenIdle;   // palettes are created once AutoCAD has started
                link = new Link(host, port, OnFrameLine)
                {
                    OnConnected = () => ui.Post(_ => Connected(), null),
                    OnDisconnected = () => ui.Post(_ => Disconnected(), null),
                };
                Log.Forward = link.Send;
                link.Start();
                Log.Info("plugin", "APEX plugin starting, APEX at " + host + ":" + port + "; log file " + (Log.File ?? "not writable"));

                var dm = AcApp.DocumentManager;
                dm.DocumentCreated += OnDocumentCreated;
                dm.DocumentActivated += OnDocumentActivated;
                dm.DocumentToBeDestroyed += OnDocumentToBeDestroyed;
                foreach (Document d in dm) Hook(d);

                timer = new System.Windows.Forms.Timer { Interval = TickMs };
                timer.Tick += OnTick;
                timer.Start();
            }
            catch (System.Exception ex)
            {
                Log.Error("plugin", "APEX plugin failed to start", ex);
            }
        }

        public void Terminate()
        {
            Log.Info("plugin", "APEX plugin stopping");
            timer?.Stop();
            voice?.Dispose();
            AcApp.Idle -= CreateDockWhenIdle;
            var dm = AcApp.DocumentManager;
            dm.DocumentCreated -= OnDocumentCreated;
            dm.DocumentActivated -= OnDocumentActivated;
            dm.DocumentToBeDestroyed -= OnDocumentToBeDestroyed;
            foreach (var d in new List<Document>(hookedDocs)) Unhook(d);
            Log.Forward = null;
            Log.CommandLine = null;
            link?.Dispose();
        }

        void CreateDockWhenIdle(object sender, EventArgs e)
        {
            AcApp.Idle -= CreateDockWhenIdle;
            EnsureDock();
        }

        Dock EnsureDock()
        {
            if (dock != null) return dock;
            try
            {
                dock = new Dock(Guide) { Host = host, Port = port };
                dock.SetConnected(link != null && link.Connected);
            }
            catch (System.Exception ex)
            {
                Log.Error("dock", "could not create the APEX palette", ex);
                return dock;
            }
            try
            {
                voice = new Voice(dock, audio => Guide("ask_audio", new Dictionary<string, object> { ["audio"] = audio }), ui);
            }
            catch (System.Exception ex)
            {
                Log.Warn("voice", "push-to-talk is not available", ex);
            }
            return dock;
        }

        // ----- connection --------------------------------------------------------------------------

        void Connected()
        {
            EnsureDock()?.SetConnected(true);
            commandsSent = false;
            SendCommands();
            SendState("connect");
        }

        void Disconnected()
        {
            EnsureDock()?.SetConnected(false);
            voice?.Cancel();             // nothing to send it to
            hud.Clear();                 // no highlight or marker left on screen while APEX is away
        }

        void Send(Dictionary<string, object> message, bool transient = false)
        {
            message["platform"] = "autocad";
            string line = Format.Json(message);
            if (transient) link.SendTransient(line); else link.Send(line);
        }

        // From the dock: {"op": "guide", "action": "ask" | "ask_audio" | "next" | "back" | "stop" | "clear" | "goto", ...}.
        void Guide(string action, Dictionary<string, object> extra)
        {
            var message = new Dictionary<string, object> { ["op"] = "guide", ["action"] = action };
            if (extra != null) foreach (var kv in extra) message[kv.Key] = kv.Value;
            Send(message, true);
        }

        internal void SendCommands()
        {
            if (!link.Connected || !Ribbon.Ready) return;   // sent once the ribbon exists (see OnTick)
            try
            {
                buttons = Ribbon.Scan();
                Send(Ribbon.CommandsMessage(buttons));
                commandsSent = true;
                Log.Debug("ribbon", "sent " + buttons.Count + " ribbon buttons");
            }
            catch (System.Exception ex)
            {
                Log.Warn("ribbon", "could not read the ribbon", ex);
                commandsSent = true;     // do not retry every tick
            }
        }

        void SendState(string reason)
        {
            dirty = false;
            try
            {
                Send(new Dictionary<string, object> { ["op"] = "cad_state", ["reason"] = reason, ["state"] = CadState.Read() });
            }
            catch (System.Exception ex)
            {
                Log.Warn("state", "could not read the drawing: " + ex.Message);
            }
        }

        void MarkDirty()
        {
            dirty = true;
            lastChange = DateTime.UtcNow;
        }

        // cad_state after changes (once they settle) and when the drawing, command, selection or modes change.
        void OnTick(object sender, EventArgs e)
        {
            try { voice?.Tick(); } catch (System.Exception ex) { Log.Debug("voice", "tick: " + ex.Message); }
            if (!link.Connected) return;
            try
            {
                if (!commandsSent) SendCommands();
                var now = DateTime.UtcNow;
                if ((now - lastPoll).TotalMilliseconds >= PollMs)
                {
                    lastPoll = now;
                    string current = CadState.Look();
                    if (current != look) { look = current; MarkDirty(); }
                }
                if (dirty && (now - lastChange).TotalMilliseconds >= StateDelayMs) SendState("change");
            }
            catch (System.Exception ex)
            {
                Log.Debug("state", "tick: " + ex.Message);
            }
        }

        // ----- frames from APEX --------------------------------------------------------------------

        void OnFrameLine(string line)
        {
            JsonDocument parsed;
            try { parsed = JsonDocument.Parse(line); }
            catch (JsonException ex) { Log.Warn("link", "bad frame from APEX: " + ex.Message); return; }
            var first = parsed.RootElement;
            if (first.TryGetProperty("op", out var kind) && kind.ValueKind == JsonValueKind.String
                && kind.GetString() == "log_config")
            {
                using (parsed) Log.ApplyConfig(first);
                return;
            }
            ui.Post(_ =>
            {
                using (parsed)
                {
                    try
                    {
                        var root = parsed.RootElement;
                        if (root.TryGetProperty("op", out var op) && op.GetString() == "overlay") HandleFrame(root);
                    }
                    catch (System.Exception ex)
                    {
                        Log.Error("dock", "could not show the frame", ex);
                    }
                }
            }, null);
        }

        void HandleFrame(JsonElement frame)
        {
            if (frame.TryGetProperty("seq", out var seq) && seq.TryGetInt64(out long n))
            {
                if (n == lastSeq) return;
                lastSeq = n;
            }
            var (chat, lines, tool) = ChatView.Read(frame);
            string where = "";
            if (tool != null)
            {
                if (buttons.Count == 0 && Ribbon.Ready) buttons = Ribbon.Scan();
                where = Ribbon.Where(buttons, tool);
            }
            EnsureDock()?.Apply(chat, lines, where);
            try { hud.Apply(frame, buttons, tool); } catch (System.Exception ex) { Log.Warn("hud", "could not mark the drawing", ex); }
        }

        // ----- events to APEX ----------------------------------------------------------------------

        void OnDocumentCreated(object s, DocumentCollectionEventArgs e) { Emit("DocumentCreated", Name(e.Document), "document"); Hook(e.Document); MarkDirty(); }
        void OnDocumentActivated(object s, DocumentCollectionEventArgs e) { Emit("DocumentActivated", Name(e.Document), "document"); Hook(e.Document); MarkDirty(); }
        void OnDocumentToBeDestroyed(object s, DocumentCollectionEventArgs e) { Emit("DocumentToBeDestroyed", Name(e.Document), "document"); Unhook(e.Document); MarkDirty(); }

        static string Name(Document doc) { return doc == null ? "" : CadState.DrawingName(doc); }

        void Hook(Document doc)
        {
            if (doc == null || !hookedDocs.Add(doc)) return;
            doc.CommandWillStart += OnCommandWillStart;
            doc.CommandEnded += OnCommandEnded;
            doc.CommandCancelled += OnCommandEnded;
            doc.CommandFailed += OnCommandEnded;
            var db = doc.Database;
            hookedDbs[doc] = db;
            db.ObjectAppended += OnAppended;
            db.ObjectModified += OnModified;
            db.ObjectErased += OnErased;
        }

        void Unhook(Document doc)
        {
            if (!hookedDocs.Remove(doc)) return;
            doc.CommandWillStart -= OnCommandWillStart;
            doc.CommandEnded -= OnCommandEnded;
            doc.CommandCancelled -= OnCommandEnded;
            doc.CommandFailed -= OnCommandEnded;
            if (hookedDbs.TryGetValue(doc, out var db))
            {
                db.ObjectAppended -= OnAppended;
                db.ObjectModified -= OnModified;
                db.ObjectErased -= OnErased;
                hookedDbs.Remove(doc);
            }
        }

        void OnCommandWillStart(object s, CommandEventArgs e) { Emit("CommandWillStart", e.GlobalCommandName, "command", e.GlobalCommandName); MarkDirty(); }
        void OnCommandEnded(object s, CommandEventArgs e) { Emit("CommandEnded", e.GlobalCommandName, "command", e.GlobalCommandName); MarkDirty(); }
        void OnAppended(object s, ObjectEventArgs e) { EmitObject("ObjectAppended", e.DBObject); }
        void OnModified(object s, ObjectEventArgs e) { if (!e.DBObject.IsErased) EmitObject("ObjectModified", e.DBObject); }
        // Erased also reports an unerase (undo of an erase, redo of a draw): that object is back.
        void OnErased(object s, ObjectErasedEventArgs e) { EmitObject(e.Erased ? "ObjectErased" : "ObjectUnerased", e.DBObject); }

        // Drawing objects only (not layers, dictionaries...). Handlers read the handle and the object's type;
        // the geometry is read later, with the state.
        void EmitObject(string kind, DBObject obj)
        {
            if (!(obj is Entity)) return;
            Emit(kind, obj.ObjectId.Handle.ToString(), CadState.TypeName(obj));
            MarkDirty();
        }

        void Emit(string kind, string id, string type, string cmd = "")
        {
            Send(new Dictionary<string, object>
            {
                ["ts"] = Format.NowNs(),
                ["kind"] = kind,
                ["id"] = id,
                ["type"] = type,
                ["props"] = new Dictionary<string, object>(),
                ["cmd"] = cmd,
            });
        }
    }

    public class Commands
    {
        // APEX: show the APEX palette.
        [CommandMethod("APEX")]
        public void ShowDock()
        {
            Plugin.Current?.DockPanel?.Show();
        }

        // APEXASK: ask APEX from the command line, as from the dock's ask box.
        [CommandMethod("APEXASK")]
        public void Ask()
        {
            var dock = Plugin.Current?.DockPanel;
            if (dock == null) return;
            if (!dock.Connected) { Ribbon.Message("APEX is not connected."); return; }
            var ed = AcApp.DocumentManager.MdiActiveDocument?.Editor;
            if (ed == null) return;
            var res = ed.GetString(new Autodesk.AutoCAD.EditorInput.PromptStringOptions("\nAsk APEX: ") { AllowSpaces = true });
            if (res.Status == Autodesk.AutoCAD.EditorInput.PromptStatus.OK && res.StringResult.Trim().Length > 0)
                dock.AskText(res.StringResult);
        }

        // APEXGUIDE: the dock's Next / Back / Stop / Clear from the command line.
        [CommandMethod("APEXGUIDE")]
        public void GuideButtons()
        {
            var dock = Plugin.Current?.DockPanel;
            var ed = AcApp.DocumentManager.MdiActiveDocument?.Editor;
            if (dock == null || ed == null) return;
            var options = new Autodesk.AutoCAD.EditorInput.PromptKeywordOptions("\nAPEX guide [Next/Back/Stop/Clear]", "Next Back Stop Clear")
            {
                AllowNone = true,
            };
            options.Keywords.Default = "Next";
            var res = ed.GetKeywords(options);
            if (res.Status != Autodesk.AutoCAD.EditorInput.PromptStatus.OK) return;
            string choice = string.IsNullOrEmpty(res.StringResult) ? "Next" : res.StringResult;
            if (!dock.Press(choice)) Ribbon.Message("APEX: " + choice + " is not available now.");
        }

        // APEXVOICE: Hold to Ask from the command line: Start, then Send (or Cancel). Used by tools/autocad_smoke.py.
        [CommandMethod("APEXVOICE")]
        public void VoiceCommand()
        {
            var voice = Plugin.Current?.VoiceInput;
            var ed = AcApp.DocumentManager.MdiActiveDocument?.Editor;
            if (voice == null || ed == null) return;
            var options = new Autodesk.AutoCAD.EditorInput.PromptKeywordOptions("\nAPEX voice [Start/Send/Cancel]", "Start Send Cancel")
            {
                AllowNone = true,
            };
            string fallback = voice.Recording ? "Send" : "Start";
            options.Keywords.Default = fallback;
            var res = ed.GetKeywords(options);
            if (res.Status != Autodesk.AutoCAD.EditorInput.PromptStatus.OK) return;
            string choice = string.IsNullOrEmpty(res.StringResult) ? fallback : res.StringResult;
            if (choice == "Start") { if (!voice.Start()) Ribbon.Message("APEX: voice is not available now."); }
            else voice.Stop(choice == "Send");
        }

        // APEXCOMMANDS: write the ribbon's commands for tools/update_autocad_commands.py.
        [CommandMethod("APEXCOMMANDS")]
        public void DumpCommands()
        {
            try
            {
                var found = Ribbon.Scan();
                string path = Ribbon.Dump(found);
                Ribbon.Message("APEX: " + found.Count + " ribbon buttons written to " + path);
            }
            catch (System.Exception ex)
            {
                Log.Error("ribbon", "APEXCOMMANDS failed", ex);
            }
        }

        // APEXDOCKSTATE: log what the APEX palette and the HUD show (used by tools/autocad_smoke.py).
        [CommandMethod("APEXDOCKSTATE")]
        public void DockState()
        {
            var dock = Plugin.Current?.DockPanel;
            if (dock == null) return;
            var shown = dock.Describe();
            shown["highlighted"] = Ribbon.Highlighted;
            shown["markers"] = Plugin.Current.HudLayer?.Markers ?? 0;
            var voice = Plugin.Current.VoiceInput;
            if (voice != null) shown["voice"] = voice.Describe();
            Log.Info("smoke", "dock " + Format.Json(shown));
        }
    }
}
