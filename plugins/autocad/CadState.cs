using System;
using System.Collections.Generic;
using System.IO;
using Autodesk.AutoCAD.ApplicationServices;
using Autodesk.AutoCAD.DatabaseServices;
using Autodesk.AutoCAD.EditorInput;
using AcApp = Autodesk.AutoCAD.ApplicationServices.Application;

namespace Cangi
{
    // The open drawings for the guide, in the shape the QCAD plugin sends (src/apex/guide/context.py):
    //   {"application", "active_document", "command", "space", "selection", "modes",
    //    "documents": [{"name", "label", "file", "units", "current_layer", "layers", "extent", "truncated",
    //                   "objects": [{"name": handle, "label", "type", "layer", "props"}]}]}
    // Read on the UI thread; every object is read on its own, so one that cannot be read is left out.
    public static class CadState
    {
        public const int MaxObjects = 150;     // objects per drawing sent with their geometry; the rest are counted
        const int MaxExtentScan = 5000;        // objects measured for the drawing's extent
        const int MaxSelection = 20;
        const int MaxPolylinePoints = 8;       // a polyline with at most this many vertices lists them

        static readonly Dictionary<string, string> Labels = new Dictionary<string, string>
        {
            ["line"] = "Line", ["circle"] = "Circle", ["arc"] = "Arc", ["polyline"] = "Polyline", ["ellipse"] = "Ellipse",
            ["point"] = "Point", ["dimension"] = "Dimension", ["hatch"] = "Hatch", ["text"] = "Text", ["spline"] = "Spline",
            ["block"] = "Block", ["leader"] = "Leader", ["xline"] = "Construction Line", ["ray"] = "Ray",
            ["region"] = "Region", ["table"] = "Table",
        };

        // The guide's entity type, as the QCAD plugin names them; other classes by their own name.
        public static string TypeName(DBObject obj)
        {
            switch (obj)
            {
                case Line _: return "line";
                case Circle _: return "circle";
                case Arc _: return "arc";
                case Polyline _: case Polyline2d _: case Polyline3d _: return "polyline";
                case Ellipse _: return "ellipse";
                case DBPoint _: return "point";
                case Dimension _: return "dimension";
                case Hatch _: return "hatch";
                case DBText _: case MText _: return "text";
                case Spline _: return "spline";
                case Table _: return "table";
                case BlockReference _: return "block";
                case MLeader _: case Leader _: return "leader";
                case Xline _: return "xline";
                case Ray _: return "ray";
                case Region _: return "region";
                default: return obj.GetType().Name.ToLowerInvariant();
            }
        }

        public static string Label(string type, string handle)
        {
            return (Labels.TryGetValue(type, out var l) ? l : "Object") + " " + handle;
        }

        // Geometry as short text, for the prompt and the change history.
        static Dictionary<string, object> Props(Entity e, string type, Transaction tr)
        {
            var p = new Dictionary<string, object>();
            try
            {
                switch (e)
                {
                    case Line l:
                        p["from"] = Format.Pt(l.StartPoint.X, l.StartPoint.Y);
                        p["to"] = Format.Pt(l.EndPoint.X, l.EndPoint.Y);
                        p["length"] = Format.Round(l.Length);
                        p["angle"] = Format.Deg(l.Angle);
                        break;
                    case Circle c:
                        p["center"] = Format.Pt(c.Center.X, c.Center.Y);
                        p["radius"] = Format.Round(c.Radius);
                        break;
                    case Arc a:
                        p["center"] = Format.Pt(a.Center.X, a.Center.Y);
                        p["radius"] = Format.Round(a.Radius);
                        p["start angle"] = Format.Deg(a.StartAngle);
                        p["end angle"] = Format.Deg(a.EndAngle);
                        break;
                    case Polyline pl:
                        p["vertices"] = pl.NumberOfVertices;
                        p["closed"] = pl.Closed;
                        p["length"] = Format.Round(pl.Length);
                        if (pl.NumberOfVertices <= MaxPolylinePoints)
                        {
                            var pts = new List<string>();
                            for (int i = 0; i < pl.NumberOfVertices; i++)
                            {
                                var v = pl.GetPoint2dAt(i);
                                pts.Add(Format.Pt(v.X, v.Y));
                            }
                            p["points"] = string.Join(" ", pts);
                        }
                        break;
                    case Ellipse el:
                        p["center"] = Format.Pt(el.Center.X, el.Center.Y);
                        p["major radius"] = Format.Round(el.MajorAxis.Length);
                        p["ratio"] = Format.Round(el.RadiusRatio);
                        break;
                    case DBPoint pt:
                        p["position"] = Format.Pt(pt.Position.X, pt.Position.Y);
                        break;
                    case Dimension d:
                        p["value"] = Format.Round(d.Measurement);
                        break;
                    case DBText t:
                        p["text"] = Trim(t.TextString);
                        p["position"] = Format.Pt(t.Position.X, t.Position.Y);
                        break;
                    case MText mt:
                        p["text"] = Trim(mt.Text);
                        p["position"] = Format.Pt(mt.Location.X, mt.Location.Y);
                        break;
                    case Hatch h:
                        p["pattern"] = h.PatternName;
                        break;
                    case BlockReference br:
                        var btr = (BlockTableRecord)tr.GetObject(br.DynamicBlockTableRecord, OpenMode.ForRead);
                        p["block"] = btr.Name;
                        p["position"] = Format.Pt(br.Position.X, br.Position.Y);
                        break;
                }
            }
            catch (System.Exception)
            {
                // Some objects cannot report a value (an empty polyline, a proxy); the type alone still helps.
            }
            return p;
        }

        static string Trim(string text)
        {
            text = (text ?? "").Replace("\r", " ").Replace("\n", " ");
            return text.Length > 60 ? text.Substring(0, 60) : text;
        }

        public static string DrawingName(Document doc) { return Path.GetFileName(doc.Name); }

        static Dictionary<string, object> Drawing(Document doc)
        {
            var db = doc.Database;
            string name = DrawingName(doc);
            var objects = new List<object>();
            var layers = new List<string>();
            string current = "";
            int total = 0;
            double minX = double.MaxValue, minY = double.MaxValue, maxX = double.MinValue, maxY = double.MinValue;
            using (var tr = db.TransactionManager.StartOpenCloseTransaction())
            {
                var lt = (LayerTable)tr.GetObject(db.LayerTableId, OpenMode.ForRead);
                foreach (ObjectId id in lt)
                {
                    try { layers.Add(((LayerTableRecord)tr.GetObject(id, OpenMode.ForRead)).Name); }
                    catch (System.Exception) { }
                }
                try { current = ((LayerTableRecord)tr.GetObject(db.Clayer, OpenMode.ForRead)).Name; }
                catch (System.Exception) { }

                var bt = (BlockTable)tr.GetObject(db.BlockTableId, OpenMode.ForRead);
                var model = (BlockTableRecord)tr.GetObject(bt[BlockTableRecord.ModelSpace], OpenMode.ForRead);
                foreach (ObjectId id in model)
                {
                    if (id.IsErased) continue;
                    total++;
                    if (objects.Count >= MaxObjects && total > MaxExtentScan) continue;
                    Entity e;
                    try { e = tr.GetObject(id, OpenMode.ForRead) as Entity; }
                    catch (System.Exception) { continue; }
                    if (e == null) continue;
                    if (total <= MaxExtentScan && !(e is Xline) && !(e is Ray))
                    {
                        try
                        {
                            var box = e.GeometricExtents;
                            minX = Math.Min(minX, box.MinPoint.X); minY = Math.Min(minY, box.MinPoint.Y);
                            maxX = Math.Max(maxX, box.MaxPoint.X); maxY = Math.Max(maxY, box.MaxPoint.Y);
                        }
                        catch (System.Exception) { }
                    }
                    if (objects.Count >= MaxObjects) continue;
                    string type = TypeName(e);
                    string handle = id.Handle.ToString();
                    objects.Add(new Dictionary<string, object>
                    {
                        ["name"] = handle, ["label"] = Label(type, handle), ["type"] = type, ["layer"] = e.Layer,
                        ["props"] = Props(e, type, tr),
                    });
                }
                tr.Commit();
            }
            layers.Sort(StringComparer.OrdinalIgnoreCase);
            var d = new Dictionary<string, object>
            {
                ["name"] = name, ["label"] = name, ["file"] = doc.IsNamedDrawing ? db.Filename : "",
                ["units"] = Format.Units((int)db.Insunits), ["current_layer"] = current, ["layers"] = layers,
                ["objects"] = objects, ["truncated"] = Math.Max(0, total - objects.Count),
            };
            if (minX <= maxX) d["extent"] = Format.Pt(minX, minY) + " to " + Format.Pt(maxX, maxY);
            return d;
        }

        static int IntVar(string name)
        {
            try { return Convert.ToInt32(AcApp.GetSystemVariable(name)); }
            catch (System.Exception) { return 0; }
        }

        public static Dictionary<string, object> Modes()
        {
            int osmode = IntVar("OSMODE");
            return new Dictionary<string, object>
            {
                ["osnap"] = Format.OsnapOn(osmode), ["osnap_modes"] = Format.OsnapModes(osmode),
                ["ortho"] = IntVar("ORTHOMODE") != 0, ["polar"] = (IntVar("AUTOSNAP") & 8) != 0,
                ["dynamic_input"] = IntVar("DYNMODE") > 0, ["grid"] = IntVar("GRIDMODE") != 0,
                ["snap"] = IntVar("SNAPMODE") != 0,
            };
        }

        static string Space()
        {
            if (IntVar("TILEMODE") == 1) return "Model";
            try { return LayoutManager.Current.CurrentLayout; } catch (System.Exception) { return "Layout"; }
        }

        // Handles of the objects selected now (the pickfirst set) in the active drawing.
        public static ObjectId[] Selected(Document doc)
        {
            try
            {
                var res = doc.Editor.SelectImplied();
                if (res.Status == PromptStatus.OK && res.Value != null) return res.Value.GetObjectIds();
            }
            catch (System.Exception) { }
            return new ObjectId[0];
        }

        static List<string> SelectionLabels(Document doc)
        {
            var labels = new List<string>();
            var ids = Selected(doc);
            if (ids.Length == 0) return labels;
            using (var tr = doc.Database.TransactionManager.StartOpenCloseTransaction())
            {
                foreach (var id in ids)
                {
                    if (labels.Count >= MaxSelection) break;
                    try { labels.Add(Label(TypeName(tr.GetObject(id, OpenMode.ForRead)), id.Handle.ToString())); }
                    catch (System.Exception) { }
                }
                tr.Commit();
            }
            return labels;
        }

        public static string Product()
        {
            try
            {
                string product = HostApplicationServices.Current.Product;
                if (!string.IsNullOrEmpty(product)) return product;
            }
            catch (System.Exception) { }
            return "AutoCAD " + AcApp.Version;
        }

        public static string RunningCommand(Document doc)
        {
            try { return (doc?.CommandInProgress ?? "").TrimStart('\'', '_', '.').ToUpperInvariant(); }
            catch (System.Exception) { return ""; }
        }

        public static Dictionary<string, object> Read()
        {
            var dm = AcApp.DocumentManager;
            var active = dm.MdiActiveDocument;
            var documents = new List<object>();
            foreach (Document doc in dm)
            {
                try { documents.Add(Drawing(doc)); }
                catch (System.Exception ex) { Log.Debug("state", "could not read " + doc.Name + ": " + ex.Message); }
            }
            var state = new Dictionary<string, object>
            {
                ["application"] = Product(), ["documents"] = documents,
                ["active_document"] = active == null ? null : DrawingName(active),
                ["command"] = RunningCommand(active), ["space"] = Space(), ["modes"] = Modes(),
                ["selection"] = active == null ? new List<string>() : SelectionLabels(active),
            };
            return state;
        }

        // A short fingerprint of what the user sees (drawings, command, selection, modes): when it changes, the
        // state is sent again although no object changed.
        public static string Look()
        {
            var dm = AcApp.DocumentManager;
            var active = dm.MdiActiveDocument;
            var parts = new List<string> { dm.Count.ToString(), active == null ? "" : active.Name, RunningCommand(active), Space(),
                                           IntVar("OSMODE") + "/" + IntVar("ORTHOMODE") + "/" + IntVar("AUTOSNAP") + "/" +
                                           IntVar("DYNMODE") + "/" + IntVar("GRIDMODE") + "/" + IntVar("SNAPMODE") };
            if (active != null)
                foreach (var id in Selected(active)) parts.Add(id.Handle.ToString());
            return string.Join("|", parts);
        }
    }
}
