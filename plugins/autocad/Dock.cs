using System;
using System.Collections.Generic;
using System.Drawing;
using System.Text.Json;
using System.Windows.Forms;
using Autodesk.AutoCAD.Windows;

namespace Cangi
{
    // The APEX palette, as the QCAD and FreeCAD docks: status line, the shared conversation (steps link to
    // goto), the current step with where to find its tool, Back / Next / Stop / Clear and the ask box.
    // Must be used from the UI thread.
    public class Dock
    {
        static readonly Guid PaletteId = new Guid("6f0c7f43-2a4b-4b8e-9d6e-5a1d3c0b7a21");
        static readonly Color StepBack = ColorTranslator.FromHtml("#eaf2ff");
        static readonly Color StepText = ColorTranslator.FromHtml("#10302e");

        readonly PaletteSet palette;
        readonly Label status;
        readonly WebBrowser chat;
        readonly Label step;
        readonly TextBox askBox;
        readonly Button askButton;
        readonly Dictionary<string, Button> nav = new Dictionary<string, Button>();
        readonly TableLayoutPanel askRow;
        readonly Action<string, Dictionary<string, object>> guide;   // (action, extra fields) -> APEX
        string shownChat;
        bool connected, hasPlan;

        public string Host = "127.0.0.1";
        public int Port = 8765;

        public Dock(Action<string, Dictionary<string, object>> guide)
        {
            this.guide = guide;
            var root = new TableLayoutPanel { Dock = DockStyle.Fill, ColumnCount = 1, RowCount = 5, Padding = new Padding(4) };
            root.RowStyles.Add(new RowStyle(SizeType.AutoSize));
            root.RowStyles.Add(new RowStyle(SizeType.Percent, 100));
            root.RowStyles.Add(new RowStyle(SizeType.AutoSize));
            root.RowStyles.Add(new RowStyle(SizeType.AutoSize));
            root.RowStyles.Add(new RowStyle(SizeType.AutoSize));

            status = new Label { Name = "ApexStatus", AutoSize = true, Dock = DockStyle.Fill, Padding = new Padding(2, 2, 2, 4) };
            chat = new WebBrowser
            {
                Name = "ApexChat", Dock = DockStyle.Fill, ScriptErrorsSuppressed = true, AllowWebBrowserDrop = false,
                IsWebBrowserContextMenuEnabled = false, WebBrowserShortcutsEnabled = false, MinimumSize = new Size(120, 120),
            };
            chat.Navigating += OnNavigating;
            chat.DocumentCompleted += (s, e) => ScrollToEnd();
            step = new Label
            {
                Name = "ApexStep", AutoSize = true, Dock = DockStyle.Fill, BackColor = StepBack, ForeColor = StepText,
                Padding = new Padding(6), Margin = new Padding(0, 4, 0, 4), Visible = false,
            };
            var navRow = new FlowLayoutPanel { AutoSize = true, Dock = DockStyle.Fill, WrapContents = true };
            foreach (string name in new[] { "Back", "Next", "Stop", "Clear" })
            {
                var b = new Button { Name = "Apex" + name, Text = name, AutoSize = true };
                string action = name.ToLowerInvariant();
                b.Click += (s, e) => guide(action, null);
                nav[name] = b;
                navRow.Controls.Add(b);
            }
            askRow = new TableLayoutPanel { AutoSize = true, Dock = DockStyle.Fill, RowCount = 1, ColumnCount = 0 };
            askBox = new TextBox
            {
                Name = "ApexAsk", Dock = DockStyle.Fill, PlaceholderText = "Ask APEX, e.g. draw an 80 by 50 plate with a centred hole",
            };
            askBox.KeyDown += (s, e) =>
            {
                if (e.KeyCode != Keys.Enter) return;
                e.Handled = e.SuppressKeyPress = true;
                Ask();
            };
            // AutoCAD sends keys to its command line unless the palette keeps the focus while the user types.
            askBox.GotFocus += (s, e) => { if (palette != null) palette.KeepFocus = true; };
            askBox.LostFocus += (s, e) => { if (palette != null) palette.KeepFocus = false; };
            askButton = new Button { Name = "ApexAskButton", Text = "Ask", AutoSize = true };
            askButton.Click += (s, e) => Ask();
            AddColumn(askBox, new ColumnStyle(SizeType.Percent, 100));
            AddColumn(askButton, new ColumnStyle(SizeType.AutoSize));

            root.Controls.Add(status, 0, 0);
            root.Controls.Add(chat, 0, 1);
            root.Controls.Add(step, 0, 2);
            root.Controls.Add(navRow, 0, 3);
            root.Controls.Add(askRow, 0, 4);
            var panel = new UserControl { Name = "ApexDock" };
            panel.Controls.Add(root);
            root.SizeChanged += (s, e) => { status.MaximumSize = new Size(root.ClientSize.Width - 8, 0); step.MaximumSize = status.MaximumSize; };

            palette = new PaletteSet("APEX", "APEX", PaletteId)
            {
                Style = PaletteSetStyles.ShowCloseButton | PaletteSetStyles.ShowAutoHideButton | PaletteSetStyles.ShowPropertiesMenu,
                MinimumSize = new Size(260, 320),
                DockEnabled = DockSides.Left | DockSides.Right,
            };
            palette.Add("APEX", panel);
            SetChat(ChatView.Empty);
            UpdateControls();
        }

        void AddColumn(Control control, ColumnStyle style)
        {
            askRow.ColumnCount += 1;
            askRow.ColumnStyles.Add(style);
            askRow.Controls.Add(control, askRow.ColumnCount - 1, 0);
        }

        // Adds a control to the right of the ask box (the voice button).
        public void AddToAskRow(Control control)
        {
            AddColumn(control, new ColumnStyle(SizeType.AutoSize));
        }

        public void Show()
        {
            if (!palette.Visible) palette.Visible = true;
        }

        public bool Connected => connected;

        // APEXASK and APEXGUIDE: the same as typing in the ask box or clicking a button.
        public void AskText(string text)
        {
            askBox.Text = text;
            Ask();
        }

        public bool Press(string name)
        {
            if (!nav.TryGetValue(name, out var button) || !button.Enabled) return false;
            button.PerformClick();
            return true;
        }

        void Ask()
        {
            string text = askBox.Text.Trim();
            if (text.Length == 0 || !connected) return;
            askBox.Text = "";
            guide("ask", new Dictionary<string, object> { ["text"] = text });
        }

        void OnNavigating(object sender, WebBrowserNavigatingEventArgs e)
        {
            string url = e.Url?.OriginalString ?? "";
            if (url.StartsWith("about:", StringComparison.OrdinalIgnoreCase)) return;
            e.Cancel = true;
            if (url.StartsWith("goto:", StringComparison.OrdinalIgnoreCase) && int.TryParse(url.Substring(5).Trim('/'), out int index))
                guide("goto", new Dictionary<string, object> { ["index"] = index });
        }

        void SetChat(string body)
        {
            if (body == shownChat) return;
            shownChat = body;
            chat.DocumentText = ChatView.Page(body);
        }

        void ScrollToEnd()
        {
            try { chat.Document?.GetElementById("end")?.ScrollIntoView(false); }
            catch (System.Exception) { }
        }

        public void SetStatus(string text) { status.Text = text; }

        public void SetConnected(bool value)
        {
            connected = value;
            if (value) status.Text = "Connected to APEX.";
            UpdateControls();
        }

        public void UpdateControls()
        {
            askBox.Enabled = connected;
            askButton.Enabled = connected;
            nav["Back"].Enabled = connected && hasPlan;
            nav["Next"].Enabled = connected && hasPlan;
            nav["Stop"].Enabled = connected && hasPlan;
            nav["Clear"].Enabled = connected;
            if (!connected) status.Text = "APEX is not running; connecting to " + Host + ":" + Port + "...";
            ControlsChanged?.Invoke();
        }

        // Called after the controls' enabled state is updated (the voice button follows it).
        public event Action ControlsChanged;

        // An overlay frame: the conversation, the current step and where to find its tool (where: from the ribbon).
        public void Apply(JsonElement chatState, List<string> lines, string where)
        {
            SetChat(ChatView.Html(chatState));
            status.Text = ChatView.Status(chatState);
            hasPlan = ChatView.HasPlan(chatState);
            step.Text = ChatView.StepText(lines, where);
            step.Visible = step.Text.Length > 0;
            Show();
            UpdateControls();
        }

        // What the dock shows, for the smoke test (APEXSTATE).
        public Dictionary<string, object> Describe()
        {
            return new Dictionary<string, object>
            {
                ["visible"] = palette.Visible, ["status"] = status.Text, ["step"] = step.Visible ? step.Text : "",
                ["chat"] = shownChat ?? "", ["ask_enabled"] = askBox.Enabled, ["next_enabled"] = nav["Next"].Enabled,
            };
        }
    }
}
