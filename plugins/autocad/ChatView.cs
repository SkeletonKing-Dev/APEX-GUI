using System.Collections.Generic;
using System.Text;
using System.Text.Json;

namespace Cangi
{
    // The guide conversation as HTML, the same look as the FreeCAD and QCAD docks
    // (cangi_freecad/chatview.py, plugins/qcad/telemetry.js). No AutoCAD dependency.
    public static class ChatView
    {
        static readonly Dictionary<string, string> Origin = new Dictionary<string, string>
        {
            ["desktop"] = "you", ["dashboard"] = "dashboard", ["freecad"] = "you", ["autocad"] = "you", ["qcad"] = "you",
        };

        public const string Empty =
            "<i style='color:gray'>Ask for help with a drawing. The plan appears here and on the dashboard.</i>";

        static string Str(JsonElement e, string name)
        {
            return e.ValueKind == JsonValueKind.Object && e.TryGetProperty(name, out var v) && v.ValueKind == JsonValueKind.String
                ? v.GetString() : "";
        }

        static bool TryInt(JsonElement e, string name, out int value)
        {
            value = 0;
            return e.ValueKind == JsonValueKind.Object && e.TryGetProperty(name, out var v)
                && v.ValueKind == JsonValueKind.Number && v.TryGetInt32(out value);
        }

        static string Steps(JsonElement turn, JsonElement active)
        {
            bool live = active.ValueKind == JsonValueKind.Object && TryInt(active, "turn", out int liveTurn)
                && TryInt(turn, "id", out int id) && liveTurn == id;
            int index = 0, furthest = int.MaxValue;
            if (live)
            {
                TryInt(active, "index", out index);
                if (!TryInt(active, "furthest", out furthest)) furthest = int.MaxValue;
            }
            var sb = new StringBuilder("<ol style='margin-top:2px;margin-bottom:2px'>");
            if (turn.TryGetProperty("steps", out var steps) && steps.ValueKind == JsonValueKind.Array)
            {
                int i = 0;
                foreach (var s in steps.EnumerateArray())
                {
                    string text = Format.Escape(Str(s, "instruction"));
                    if (live && i < index) text = "<span style='color:gray'>&#10003; " + text + "</span>";
                    else if (live && i == index) text = "<b>&#9654; " + text + "</b>";
                    if (live && i <= furthest)
                        text = "<a href='goto:" + i + "' style='text-decoration:none;color:inherit'>" + text + "</a>";
                    sb.Append("<li>").Append(text).Append("</li>");
                    i++;
                }
            }
            return sb.Append("</ol>").ToString();
        }

        // state: the "chat" step's payload (apex.guide.chat.ChatLog.state), or default for none.
        public static string Html(JsonElement state)
        {
            if (state.ValueKind != JsonValueKind.Object) return Empty;
            var parts = new StringBuilder();
            state.TryGetProperty("active", out var active);
            if (state.TryGetProperty("turns", out var turns) && turns.ValueKind == JsonValueKind.Array)
            {
                foreach (var t in turns.EnumerateArray())
                {
                    string role = Str(t, "role"), kind = Str(t, "kind");
                    if (role == "user")
                    {
                        string origin = Str(t, "origin");
                        string who = Origin.TryGetValue(origin, out var o) ? o : origin;
                        parts.Append("<p style='margin:6px 0 2px 0'><span style='color:gray'>").Append(Format.Escape(who))
                             .Append(":</span> <b>").Append(Format.Escape(Str(t, "text"))).Append("</b></p>");
                    }
                    else if (kind == "error")
                    {
                        parts.Append("<p style='margin:2px 0;color:#c62828'>Error: ").Append(Format.Escape(Str(t, "text"))).Append("</p>");
                    }
                    else if (kind == "note")
                    {
                        parts.Append("<p style='margin:2px 0;color:gray'><i>").Append(Format.Escape(Str(t, "text"))).Append("</i></p>");
                    }
                    else
                    {
                        string title = Str(t, "title");
                        parts.Append("<p style='margin:2px 0 0 0'><u>").Append(Format.Escape(title.Length > 0 ? title : "Plan"))
                             .Append("</u></p>").Append(Steps(t, active));
                        if (t.TryGetProperty("sources", out var sources) && sources.ValueKind == JsonValueKind.Array
                            && sources.GetArrayLength() > 0)
                        {
                            var titles = new List<string>();
                            foreach (var s in sources.EnumerateArray()) titles.Add(Format.Escape(Str(s, "title")));
                            parts.Append("<p style='margin:0;color:gray;font-size:small'>Sources: ")
                                 .Append(string.Join(" &middot; ", titles)).Append("</p>");
                        }
                    }
                }
            }
            if (state.TryGetProperty("status", out var status) && Str(status, "state") == "thinking")
                parts.Append("<p style='color:gray'><i>Thinking...</i></p>");
            return parts.Length > 0 ? parts.ToString() : Empty;
        }

        // Status line under the title: the guide's status text, else the model in use.
        public static string Status(JsonElement state)
        {
            if (state.ValueKind != JsonValueKind.Object) return "";
            if (state.TryGetProperty("status", out var status))
            {
                string text = Str(status, "text");
                if (text.Length > 0) return text;
            }
            string backend = Str(state, "backend");
            return backend.Length > 0 ? "Model: " + backend : "";
        }

        public static bool HasPlan(JsonElement state)
        {
            return state.ValueKind == JsonValueKind.Object && state.TryGetProperty("active", out var a)
                && a.ValueKind == JsonValueKind.Object;
        }

        // The chat payload of a frame, the panel lines and the step's tool.
        public static (JsonElement chat, List<string> lines, string tool) Read(JsonElement frame)
        {
            JsonElement chat = default;
            var lines = new List<string>();
            string tool = null;
            if (frame.TryGetProperty("steps", out var steps) && steps.ValueKind == JsonValueKind.Array)
            {
                foreach (var s in steps.EnumerateArray())
                {
                    string kind = Str(s, "kind");
                    if (!s.TryGetProperty("payload", out var p)) continue;
                    if (kind == "chat") chat = p;
                    else if (kind == "panel" && p.TryGetProperty("lines", out var ls) && ls.ValueKind == JsonValueKind.Array)
                        foreach (var l in ls.EnumerateArray()) lines.Add(l.ValueKind == JsonValueKind.String ? l.GetString() : l.ToString());
                    else if (kind == "highlight" && Str(p, "tool").Length > 0) tool = Str(p, "tool");
                }
            }
            return (chat, lines, tool);
        }

        // The current step for the dock's step box: "Step 2/5", the instruction and where to find the tool, one per
        // line; "" when there is no step.
        public static string StepText(List<string> lines, string where)
        {
            if (lines.Count == 0) return "";
            string text = lines[0];
            if (lines.Count > 1) text += "\n" + string.Join(" ", lines.GetRange(1, lines.Count - 1));
            return string.IsNullOrEmpty(where) ? text : text + "\n" + where;
        }

        public static string Page(string body)
        {
            return "<!DOCTYPE html><html><head><meta charset='utf-8'><meta http-equiv='X-UA-Compatible' content='IE=edge'>"
                + "<style>body{font-family:'Segoe UI',sans-serif;font-size:9pt;margin:6px;background:#ffffff;color:#1d2a30}"
                + "ol{padding-left:20px}a{cursor:pointer}</style></head><body>" + body
                + "<a id='end'></a></body></html>";
        }
    }
}
