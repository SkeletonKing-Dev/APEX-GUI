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

        // ----- the push-to-talk shortcut ("Alt+Space", Qt's portable text as the APEX app stores it) -----

        public const int ShortcutCtrl = 1, ShortcutAlt = 2, ShortcutShift = 4, ShortcutWin = 8;

        static readonly Dictionary<string, int> NamedKeys = new Dictionary<string, int>(StringComparer.OrdinalIgnoreCase)
        {
            ["Space"] = 0x20, ["Tab"] = 0x09, ["Backspace"] = 0x08, ["Return"] = 0x0D, ["Enter"] = 0x0D, ["Esc"] = 0x1B,
            ["Escape"] = 0x1B, ["Ins"] = 0x2D, ["Insert"] = 0x2D, ["Del"] = 0x2E, ["Delete"] = 0x2E, ["Home"] = 0x24,
            ["End"] = 0x23, ["PgUp"] = 0x21, ["PgDown"] = 0x22, ["Left"] = 0x25, ["Up"] = 0x26, ["Right"] = 0x27,
            ["Down"] = 0x28, ["Pause"] = 0x13, ["Print"] = 0x2C,
            [";"] = 0xBA, ["="] = 0xBB, [","] = 0xBC, ["-"] = 0xBD, ["."] = 0xBE, ["/"] = 0xBF, ["`"] = 0xC0,
            ["["] = 0xDB, ["\\"] = 0xDC, ["]"] = 0xDD, ["'"] = 0xDE,
        };

        // (modifiers, Windows virtual-key code) of a single key combination, or (0, 0) when it is not one.
        public static (int modifiers, int key) ParseShortcut(string text)
        {
            if (string.IsNullOrWhiteSpace(text) || text.Contains(", ")) return (0, 0);   // a sequence of chords
            string[] parts = text.Trim().Split('+');
            int modifiers = 0;
            for (int i = 0; i < parts.Length - 1; i++)
            {
                switch (parts[i].Trim().ToLowerInvariant())
                {
                    case "ctrl": modifiers |= ShortcutCtrl; break;
                    case "alt": modifiers |= ShortcutAlt; break;
                    case "shift": modifiers |= ShortcutShift; break;
                    case "meta": case "win": modifiers |= ShortcutWin; break;
                    default: return (0, 0);
                }
            }
            string name = parts[parts.Length - 1].Trim();
            int key = 0;
            if (name.Length == 1 && char.IsLetterOrDigit(name[0]) && name[0] < 128) key = char.ToUpperInvariant(name[0]);
            else if (NamedKeys.TryGetValue(name, out int named)) key = named;
            else if (name.Length >= 2 && (name[0] == 'F' || name[0] == 'f') && int.TryParse(name.Substring(1), out int f)
                     && f >= 1 && f <= 24) key = 0x70 + f - 1;
            return key == 0 ? (0, 0) : (modifiers, key);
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
