using System;
using System.Collections.Generic;
using System.IO;
using Autodesk.AutoCAD.DatabaseServices;
using Autodesk.Windows;
using AcApp = Autodesk.AutoCAD.ApplicationServices.Application;

namespace Cangi
{
    // AutoCAD's ribbon as the guide's tool list: every button with the command its macro runs. The id is the
    // global command name (LINE), as in src/apex/guide/data/autocad_commands.json.
    public static class Ribbon
    {
        public class Button
        {
            public string Command, Label, Tab, Panel, Tip, Macro;
            public RibbonItem Item;
            public RibbonTab TabItem;
            public RibbonPanel PanelItem;
            public RibbonListButton Group;   // the drop-down (split button) holding it, if any
            public string Place => Panel.Length > 0 ? Tab + " > " + Panel : Tab;
        }

        static Dictionary<string, List<string>> aliases;

        public static bool Ready => ComponentManager.Ribbon != null;

        // Every command button on the ribbon's (non-contextual) tabs, in ribbon order. Must run on the UI thread.
        public static List<Button> Scan()
        {
            var found = new List<Button>();
            var ribbon = ComponentManager.Ribbon;
            if (ribbon == null) return found;
            foreach (RibbonTab tab in ribbon.Tabs)
            {
                if (tab == null || tab.IsContextualTab) continue;
                string tabTitle = Format.CleanLabel(tab.Title);
                foreach (RibbonPanel panel in tab.Panels)
                {
                    if (panel?.Source == null) continue;
                    Walk(panel.Source.Items, tab, panel, tabTitle, Format.CleanLabel(panel.Source.Title), null, found);
                }
            }
            return found;
        }

        static void Walk(IEnumerable<RibbonItem> items, RibbonTab tab, RibbonPanel panel, string tabTitle, string panelTitle,
                         RibbonListButton group, List<Button> found)
        {
            if (items == null) return;
            foreach (RibbonItem item in items)
            {
                switch (item)
                {
                    case null:
                        continue;
                    case RibbonListButton list:
                        Walk(list.Items, tab, panel, tabTitle, panelTitle, list, found);
                        continue;
                    case RibbonRowPanel row:
                        Walk(row.Items, tab, panel, tabTitle, panelTitle, group, found);
                        continue;
                }
                string macro = Macro(item);
                string command = Format.CommandOfMacro(macro);
                string label = Format.CleanLabel(item.Text);
                if (command.Length == 0 || label.Length == 0) continue;
                found.Add(new Button
                {
                    Command = command, Label = label, Tab = tabTitle, Panel = panelTitle, Tip = Tip(item), Macro = macro,
                    Item = item, TabItem = tab, PanelItem = panel, Group = group,
                });
            }
        }

        static string Macro(RibbonItem item)
        {
            if (item is Autodesk.AutoCAD.Ribbon.RibbonCommandButton b && !string.IsNullOrEmpty(b.Macro)) return b.Macro;
            if (item is RibbonCommandItem c && c.CommandParameter is string s) return s;
            return "";
        }

        static string Tip(RibbonItem item)
        {
            string tip = item.ToolTip is RibbonToolTip t ? t.Content as string : item.ToolTip as string;
            if (string.IsNullOrEmpty(tip)) tip = item.Description;
            return Format.CleanLabel(tip);
        }

        // The button that best stands for a command: the one whose macro is the bare command (Circle, not
        // Circle 2-Point), else the first.
        public static Button Main(List<Button> buttons, string command)
        {
            Button first = null;
            foreach (var b in buttons)
            {
                if (b.Command != command) continue;
                if (first == null) first = b;
                string rest = b.Macro.Replace("^C", "").Replace("^c", "").Trim().TrimStart('_', '.', '\'', '-');
                if (rest.Equals(command, StringComparison.OrdinalIgnoreCase)) return b;
            }
            return first;
        }

        // A command's name on the ribbon: its button's label, or the drop-down's when the drop-down holds only
        // variants of this command (Circle for "Center, Radius", "2-Point"...).
        public static string Label(List<Button> buttons, Button main)
        {
            if (main.Group == null) return main.Label;
            string group = Format.CleanLabel(main.Group.Text);
            if (group.Length == 0) return main.Label;
            foreach (var b in buttons)
                if (b.Group == main.Group && b.Command != main.Command) return main.Label;
            return group;
        }

        // The live command list for APEX: {"op": "cad_commands", "labels": {id: label}, "toolbar": {id: [label, place]}}.
        public static Dictionary<string, object> CommandsMessage(List<Button> buttons)
        {
            var labels = new Dictionary<string, string>();
            var toolbar = new Dictionary<string, string[]>();
            foreach (var b in buttons)
            {
                if (labels.ContainsKey(b.Command)) continue;
                var main = Main(buttons, b.Command);
                string label = Label(buttons, main);
                labels[b.Command] = label;
                toolbar[b.Command] = new[] { label, main.Place };
            }
            return new Dictionary<string, object>
            {
                ["op"] = "cad_commands", ["version"] = CadState.Product(), ["labels"] = labels, ["toolbar"] = toolbar,
            };
        }

        // APEXCOMMANDS: the ribbon's buttons for tools/update_autocad_commands.py.
        public static string Dump(List<Button> buttons)
        {
            var list = new List<object>();
            foreach (var b in buttons)
                list.Add(new Dictionary<string, object>
                {
                    ["id"] = b.Command, ["label"] = b.Label, ["tab"] = b.Tab, ["panel"] = b.Panel, ["tip"] = b.Tip, ["macro"] = b.Macro,
                });
            string path = Path.Combine(Log.Folder(), "autocad-commands.json");
            Directory.CreateDirectory(Log.Folder());
            File.WriteAllText(path, System.Text.Json.JsonSerializer.Serialize(new Dictionary<string, object>
            {
                ["version"] = CadState.Product(), ["buttons"] = list,
            }, new System.Text.Json.JsonSerializerOptions { WriteIndented = true }));
            return path;
        }

        // Command aliases from acad.pgp (L for LINE), read once.
        public static Dictionary<string, List<string>> Aliases()
        {
            if (aliases != null) return aliases;
            aliases = new Dictionary<string, List<string>>(StringComparer.OrdinalIgnoreCase);
            try
            {
                var db = HostApplicationServices.WorkingDatabase;
                string path = HostApplicationServices.Current.FindFile("acad.pgp", db, FindFileHint.Default);
                if (!string.IsNullOrEmpty(path) && File.Exists(path)) aliases = Format.ReadPgp(File.ReadAllText(path));
                Log.Debug("ribbon", "command aliases from " + path + ": " + aliases.Count);
            }
            catch (System.Exception ex)
            {
                Log.Debug("ribbon", "acad.pgp not read: " + ex.Message);
            }
            return aliases;
        }

        // Where to find a command: "Tool: Circle. Where: Home tab > Draw panel (Circle drop-down), or type C".
        public static string Where(List<Button> buttons, string command)
        {
            var main = Main(buttons, command);
            string typed = Format.Typed(command, Aliases());
            if (main == null) return "Tool: " + command + ". Type " + typed;
            string place = main.Panel.Length > 0 ? main.Tab + " tab > " + main.Panel + " panel" : main.Tab + " tab";
            string label = Label(buttons, main);
            if (main.Group != null)
            {
                string group = Format.CleanLabel(main.Group.Text);
                if (group.Length > 0 && group != label) place += " (" + group + " drop-down)";
                else if (label != main.Label) place += " (" + label + " drop-down > " + main.Label + ")";
            }
            return "Tool: " + label + ". Where: " + place + ", or type " + typed;
        }

        public static void Message(string text)
        {
            try { AcApp.DocumentManager.MdiActiveDocument?.Editor.WriteMessage("\n" + text + "\n"); }
            catch (System.Exception) { }
        }
    }
}
