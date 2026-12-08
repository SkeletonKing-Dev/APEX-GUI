using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.IO;
using System.Runtime.InteropServices;
using System.Threading;
using System.Windows.Forms;
using Autodesk.AutoCAD.ApplicationServices;
using Microsoft.Win32;
using AcCore = Autodesk.AutoCAD.ApplicationServices.Core.Application;

namespace Cangi
{
    // Push-to-talk, as in the FreeCAD dock (cangi_freecad/mic.py) and the QCAD dock: audio is recorded only
    // while Hold to Ask or the voice shortcut is held (at most 20 s), sent to APEX on this computer for
    // transcription ({"op": "guide", "action": "ask_audio"}) and not stored. AutoCAD shows plugins every key
    // message (PreTranslateMessage), so the shortcut works as in FreeCAD: hold while speaking, release to ask.
    // The recorder is apex-record.exe (built with the APEX desktop app), which writes 16 kHz mono signed
    // 16-bit PCM to stdout until it is stopped. Must be used from the UI thread.
    public sealed class Voice : IDisposable
    {
        public const int Rate = 16000;
        public const int MaxSeconds = 20;
        const int MaxBytes = Rate * 2 * MaxSeconds;
        const int MinBytes = Rate / 2;               // a quarter of a second
        const string DefaultShortcut = "Alt+Space";  // unless the APEX app set another (voice/shortcut)
        const string RecorderName = "apex-record.exe";
        const int ShortcutReadMs = 1200;             // the APEX app's setting is re-read this often, as in FreeCAD

        const int WM_KEYDOWN = 0x100, WM_KEYUP = 0x101, WM_SYSKEYDOWN = 0x104, WM_SYSKEYUP = 0x105;
        const int VK_SHIFT = 0x10, VK_CONTROL = 0x11, VK_MENU = 0x12, VK_LWIN = 0x5B, VK_RWIN = 0x5C;

        [DllImport("user32.dll")] static extern short GetKeyState(int key);
        [DllImport("user32.dll")] static extern IntPtr GetForegroundWindow();
        [DllImport("user32.dll")] static extern uint GetWindowThreadProcessId(IntPtr window, out uint process);

        class Take
        {
            public Process Proc;
            public readonly MemoryStream Pcm = new MemoryStream();
            public string Errors = "";
            public bool Submit, Cancelled, Stopping;
            public DateTime Started;
        }

        readonly Dock dock;
        readonly Action<string> sendAudio;             // base64 PCM -> APEX
        readonly System.Threading.SynchronizationContext ui;
        readonly Button button;
        Take rec;
        int heldKey;                                   // the shortcut's key while it is held
        bool swallowAltUp;                             // Alt was part of the shortcut: its release must not open key tips
        string shortcutText = "";
        (int modifiers, int key) shortcut;
        DateTime shortcutRead = DateTime.MinValue;

        public Voice(Dock dock, Action<string> sendAudio, System.Threading.SynchronizationContext ui)
        {
            this.dock = dock;
            this.sendAudio = sendAudio;
            this.ui = ui;
            ReadShortcut();
            button = new Button { Name = "ApexVoice", Text = "Hold to Ask", AutoSize = true };
            new ToolTip().SetToolTip(button, "Hold while you speak (up to " + MaxSeconds + " s), release to ask. Or hold "
                                             + shortcutText + ". Transcribed by APEX on this computer.");
            button.MouseDown += (s, e) => { if (e.Button == MouseButtons.Left) Start(); };
            button.MouseUp += (s, e) => { if (e.Button == MouseButtons.Left) Stop(true); };
            dock.AddToAskRow(button);
            dock.ControlsChanged += UpdateButton;
            AcCore.PreTranslateMessage += OnMessage;
            UpdateButton();
        }

        public void Dispose()
        {
            AcCore.PreTranslateMessage -= OnMessage;
            Cancel();
        }

        public bool Recording => rec != null;

        // apex-record.exe: APEX_RECORDER, else next to this plugin, else on PATH.
        public static string FindRecorder()
        {
            string own = Environment.GetEnvironmentVariable("APEX_RECORDER");
            if (!string.IsNullOrEmpty(own)) return File.Exists(own) ? own : null;
            var dirs = new List<string> { Path.GetDirectoryName(typeof(Voice).Assembly.Location) };
            dirs.AddRange((Environment.GetEnvironmentVariable("PATH") ?? "").Split(Path.PathSeparator));
            foreach (string dir in dirs)
            {
                if (string.IsNullOrWhiteSpace(dir)) continue;
                try
                {
                    string path = Path.Combine(dir.Trim().Trim('"'), RecorderName);
                    if (File.Exists(path)) return path;
                }
                catch (ArgumentException) { /* a bad PATH entry */ }
            }
            return null;
        }

        // The shortcut set in the APEX desktop app's Voice settings (QSettings "APEX" / "APEX-GUI", key
        // voice/shortcut, kept by Qt under HKCU\Software\APEX\APEX-GUI\voice), else Alt+Space.
        void ReadShortcut()
        {
            shortcutRead = DateTime.UtcNow;
            string text = DefaultShortcut;
            try
            {
                using (var key = Registry.CurrentUser.OpenSubKey(@"Software\APEX\APEX-GUI\voice"))
                    if (key?.GetValue("shortcut") is string value && value.Trim().Length > 0) text = value.Trim();
            }
            catch (System.Exception) { }
            if (text == shortcutText) return;
            var parsed = Format.ParseShortcut(text);
            if (parsed.key == 0)
            {
                Log.Warn("voice", "voice shortcut " + text + " is not a single key combination; using " + DefaultShortcut);
                text = DefaultShortcut;
                parsed = Format.ParseShortcut(text);
            }
            if (heldKey != 0) { heldKey = 0; Cancel(); }
            shortcutText = text;
            shortcut = parsed;
        }

        public void UpdateButton()
        {
            button.Enabled = Recording || (dock.Connected && FindRecorder() != null);
        }

        // ----- recording ---------------------------------------------------------------------------

        public bool Start()
        {
            if (!dock.Connected || Recording) return false;
            string recorder = FindRecorder();
            if (recorder == null)
            {
                dock.SetStatus("Voice needs the APEX microphone recorder (" + RecorderName + "), which comes with the APEX app. "
                               + "Put it next to Cangi.AutoCad.dll or on PATH.");
                return false;
            }
            var r = new Take { Started = DateTime.UtcNow };
            try
            {
                r.Proc = Process.Start(new ProcessStartInfo(recorder)
                {
                    UseShellExecute = false, CreateNoWindow = true, RedirectStandardOutput = true, RedirectStandardError = true,
                });
            }
            catch (System.Exception ex)
            {
                dock.SetStatus("Could not start the microphone recorder (" + recorder + ").");
                Log.Warn("voice", "could not start " + recorder + ": " + ex.Message);
                return false;
            }
            rec = r;
            r.Proc.ErrorDataReceived += (s, e) => { if (!string.IsNullOrWhiteSpace(e.Data)) lock (r) r.Errors = e.Data.Trim(); };
            r.Proc.BeginErrorReadLine();
            new Thread(() => Read(r)) { IsBackground = true, Name = "apex-voice" }.Start();
            button.Text = "Listening...";
            dock.SetStatus("Listening... release to ask.");
            UpdateButton();
            return true;
        }

        // On a worker thread: the recorder's output until it ends.
        void Read(Take r)
        {
            var buffer = new byte[8192];
            try
            {
                var stream = r.Proc.StandardOutput.BaseStream;
                int n;
                while ((n = stream.Read(buffer, 0, buffer.Length)) > 0)
                    lock (r)
                    {
                        int take = Math.Min(n, MaxBytes - (int)r.Pcm.Length);
                        if (take > 0) r.Pcm.Write(buffer, 0, take);
                    }
            }
            catch (System.Exception) { /* the recorder was stopped */ }
            try { r.Proc.WaitForExit(2000); } catch (System.Exception) { }
            ui.Post(_ => Done(r), null);
        }

        // Released: send the recording (send) or drop it.
        public void Stop(bool send)
        {
            var r = rec;
            if (r == null || r.Stopping) return;
            r.Stopping = true;
            r.Submit = send;
            r.Cancelled = !send;
            try { r.Proc.Kill(true); }
            catch (System.Exception) { /* it already ended */ }
        }

        public void Cancel() { Stop(false); }

        void Done(Take r)
        {
            if (rec == r) rec = null;
            button.Text = "Hold to Ask";
            UpdateButton();
            byte[] pcm;
            string errors;
            lock (r)
            {
                pcm = r.Pcm.ToArray();
                errors = r.Errors;
            }
            if (pcm.Length % 2 == 1) Array.Resize(ref pcm, pcm.Length - 1);
            try { r.Proc.Dispose(); } catch (System.Exception) { }
            if (r.Cancelled) return;
            if (!r.Submit)
            {
                dock.SetStatus("Microphone recording ended. " + (errors.Length > 0 ? errors : "Check the input device."));
                Log.Warn("voice", "recorder stopped by itself: " + (errors.Length > 0 ? errors : "no message"));
            }
            else if (pcm.Length < MinBytes)
                dock.SetStatus("Too short: hold Hold to Ask (or " + shortcutText + ") while you speak.");
            else if (dock.Connected)
            {
                sendAudio(Convert.ToBase64String(pcm));
                dock.SetStatus("Sending recording for local transcription...");
                Log.Debug("voice", "sent " + pcm.Length + " bytes of audio");
            }
            else
                dock.SetStatus("APEX is not connected; the recording was not sent.");
        }

        // Every TickMs: the 20 s limit, AutoCAD losing the focus while the shortcut is held, the APEX app's setting.
        public void Tick()
        {
            if (rec != null && !rec.Stopping && (DateTime.UtcNow - rec.Started).TotalSeconds >= MaxSeconds) Stop(true);
            if (heldKey != 0 && !AutoCadInFront())
            {
                heldKey = 0;
                Cancel();
            }
            if ((DateTime.UtcNow - shortcutRead).TotalMilliseconds >= ShortcutReadMs) ReadShortcut();
        }

        static bool AutoCadInFront()
        {
            GetWindowThreadProcessId(GetForegroundWindow(), out uint process);
            return process == (uint)Environment.ProcessId;
        }

        // ----- the shortcut ------------------------------------------------------------------------

        static int Modifiers()
        {
            int m = 0;
            if (GetKeyState(VK_CONTROL) < 0) m |= Format.ShortcutCtrl;
            if (GetKeyState(VK_MENU) < 0) m |= Format.ShortcutAlt;
            if (GetKeyState(VK_SHIFT) < 0) m |= Format.ShortcutShift;
            if (GetKeyState(VK_LWIN) < 0 || GetKeyState(VK_RWIN) < 0) m |= Format.ShortcutWin;
            return m;
        }

        void OnMessage(object sender, PreTranslateMessageEventArgs e)
        {
            var msg = e.Message;
            int kind = msg.message;
            if (kind != WM_KEYDOWN && kind != WM_SYSKEYDOWN && kind != WM_KEYUP && kind != WM_SYSKEYUP) return;
            int key = (int)(msg.wParam.ToInt64() & 0xFFFF);
            bool down = kind == WM_KEYDOWN || kind == WM_SYSKEYDOWN;
            try
            {
                if (heldKey != 0 && key == heldKey)
                {
                    if (!down)
                    {
                        heldKey = 0;
                        Stop(true);
                    }
                    e.Handled = true;                  // key repeats neither start nor send again
                    return;
                }
                if (!down && key == VK_MENU && swallowAltUp)
                {
                    swallowAltUp = false;
                    e.Handled = true;                  // Alt released after Alt+Space: no ribbon key tips
                    return;
                }
                if (!down || shortcut.key == 0 || key != shortcut.key || Modifiers() != shortcut.modifiers || !dock.Connected) return;
                e.Handled = true;
                swallowAltUp = (shortcut.modifiers & Format.ShortcutAlt) != 0;
                bool repeat = (msg.lParam.ToInt64() & 0x40000000) != 0;
                if (!repeat && Start())
                {
                    heldKey = key;
                    dock.Show();
                }
            }
            catch (System.Exception ex)
            {
                Log.Debug("voice", "key: " + ex.Message);
            }
        }

        // For APEXDOCKSTATE.
        public Dictionary<string, object> Describe()
        {
            return new Dictionary<string, object>
            {
                ["enabled"] = button.Enabled, ["recording"] = Recording, ["recorder"] = FindRecorder() ?? "", ["shortcut"] = shortcutText,
            };
        }
    }
}
