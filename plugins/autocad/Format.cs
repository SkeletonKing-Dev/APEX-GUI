using System;
using System.Collections.Generic;
using System.Globalization;
using System.Text;
using System.Text.Json;
using System.Text.RegularExpressions;

namespace Cangi
{
    // Text helpers with no AutoCAD dependency (tests/ runs them without AutoCAD).
    public static class Format
    {
        static readonly CultureInfo Inv = CultureInfo.InvariantCulture;

        // 4 decimals at most, as the QCAD plugin: 80, 12.5, 0.3333.
        public static string Num(double v)
        {
            double r = Math.Round(v, 4);
            if (r == 0) r = 0;   // no "-0"
            return r.ToString("0.####", Inv);
        }

        public static double Round(double v) { double r = Math.Round(v, 4); return r == 0 ? 0 : r; }

        public static string Pt(double x, double y) { return "(" + Num(x) + ", " + Num(y) + ")"; }

        public static double Deg(double radians) { return Round(radians * 180.0 / Math.PI); }

        public static long NowNs() { return (DateTime.UtcNow.Ticks - DateTime.UnixEpoch.Ticks) * 100L; }

        public static string Json(object value) { return JsonSerializer.Serialize(value); }

        // OSMODE bits -> running object snap names; 16384 means object snap is off (the modes are kept).
        static readonly (int bit, string name)[] Snaps =
        {
            (1, "Endpoint"), (2, "Midpoint"), (4, "Center"), (8, "Node"), (16, "Quadrant"), (32, "Intersection"),
            (64, "Insertion"), (128, "Perpendicular"), (256, "Tangent"), (512, "Nearest"),
            (2048, "Apparent Intersection"), (4096, "Extension"), (8192, "Parallel"),
        };

        public static List<string> OsnapModes(int osmode)
        {
            var names = new List<string>();
            foreach (var (bit, name) in Snaps) if ((osmode & bit) != 0) names.Add(name);
            return names;
        }

        public static bool OsnapOn(int osmode) { return (osmode & 16384) == 0 && (osmode & 0x3FFF) != 0; }

        // INSUNITS -> symbol, as the guide's prompt shows it.
        public static string Units(int insunits)
        {
            switch (insunits)
            {
                case 1: return "in";
                case 2: return "ft";
                case 3: return "mi";
                case 4: return "mm";
                case 5: return "cm";
                case 6: return "m";
                case 7: return "km";
                case 8: return "microinches";
                case 9: return "mils";
                case 10: return "yd";
                case 14: return "dm";
                default: return "unitless";
            }
        }

        // ----- ribbon macros and command aliases -----

        static readonly Regex MacroCommand = new Regex(@"^[_.'\s+\-]*([A-Za-z][A-Za-z0-9_\-]*)");

        // The command a ribbon macro runs: "^C^C_circle _2p" -> "CIRCLE", "'_.zoom _e" -> "ZOOM", "" -> "".
        // Same rule as tools/update_autocad_commands.py.
        public static string CommandOfMacro(string macro)
        {
            string text = (macro ?? "").Replace("^C", "").Replace("^c", "").Trim();
            var m = MacroCommand.Match(text);
            return m.Success ? m.Groups[1].Value.ToUpperInvariant() : "";
        }

        // A ribbon label on one line: "Multiline\nText" -> "Multiline Text".
        public static string CleanLabel(string text)
        {
            return Regex.Replace(text ?? "", @"\s+", " ").Trim();
        }

        // {COMMAND: [aliases]} from acad.pgp text ("L,        *LINE").
        public static Dictionary<string, List<string>> ReadPgp(string text)
        {
            var aliases = new Dictionary<string, List<string>>(StringComparer.OrdinalIgnoreCase);
            foreach (string raw in (text ?? "").Split('\n'))
            {
                string line = raw.Split(';')[0].Trim();
                var m = Regex.Match(line, @"^([A-Za-z0-9_\-]+)\s*,\s*\*([A-Za-z0-9_\-]+)$");
                if (!m.Success) continue;
                string cmd = m.Groups[2].Value.ToUpperInvariant();
                if (!aliases.TryGetValue(cmd, out var list)) aliases[cmd] = list = new List<string>();
                list.Add(m.Groups[1].Value.ToUpperInvariant());
            }
            return aliases;
        }

        // What to type for a command: its shortest alias, else the command itself.
        public static string Typed(string command, Dictionary<string, List<string>> aliases)
        {
            string best = command;
            if (aliases != null && aliases.TryGetValue(command, out var list))
                foreach (string a in list) if (a.Length < best.Length) best = a;
            return best;
        }

        public static string Escape(string text)
        {
            var sb = new StringBuilder();
            foreach (char c in text ?? "")
            {
                switch (c)
                {
                    case '&': sb.Append("&amp;"); break;
                    case '<': sb.Append("&lt;"); break;
                    case '>': sb.Append("&gt;"); break;
                    default: sb.Append(c); break;
                }
            }
            return sb.ToString();
        }
    }
}
