using System;
using System.Collections.Generic;
using System.Text.Json;
using Autodesk.AutoCAD.Colors;
using Autodesk.AutoCAD.DatabaseServices;
using Autodesk.AutoCAD.Geometry;
using Autodesk.AutoCAD.GraphicsInterface;
using AcApp = Autodesk.AutoCAD.ApplicationServices.Application;

namespace Cangi
{
    // Overlay built on AutoCAD facilities, as the QCAD HUD: the step's command is highlighted on the ribbon
    // (Ribbon.Highlight) and the area a step points at is circled in the drawing with transient graphics, at
    // drawing coordinates. The text of a frame is shown in the APEX dock (Dock.cs). Must be used from the UI
    // thread.
    public class Hud
    {
        // The HUD's geometry blue (cangi_freecad/hud_colors.py, the QCAD plugin's GEOMETRY_COLOR #2f7fe0).
        static readonly Color GeometryColor = Color.FromRgb(0x2f, 0x7f, 0xe0);
        const double MinMarkerFraction = 0.02;   // a region is at least this share of the drawing's (or view's) size
        readonly List<Entity> transients = new List<Entity>();

        public int Markers => transients.Count;

        // Highlights the frame's tool (buttons: the ribbon, from Ribbon.Scan) and draws its regions and arrows.
        public void Apply(JsonElement frame, List<Ribbon.Button> buttons, string tool)
        {
            Clear();
            try
            {
                if (tool != null) Ribbon.Highlight(buttons, tool);
            }
            catch (System.Exception ex)
            {
                Log.Warn("hud", "could not highlight " + tool + ": " + ex.Message);
            }
            if (!frame.TryGetProperty("steps", out var arr) || arr.ValueKind != JsonValueKind.Array) return;
            foreach (var s in arr.EnumerateArray())
            {
                if (!s.TryGetProperty("payload", out var p) || !s.TryGetProperty("kind", out var kind)) continue;
                string text = p.TryGetProperty("text", out var t) && t.ValueKind == JsonValueKind.String ? t.GetString() : "";
                switch (kind.GetString())
                {
                    case "region":
                        // A region in another space (a FreeCAD sketch) is left out.
                        string space = p.TryGetProperty("space", out var sp) && sp.ValueKind == JsonValueKind.String ? sp.GetString() : "world";
                        if (space != "world" || !TryPoint(p, "center", out var center)) continue;
                        double radius = p.TryGetProperty("radius", out var r) && r.ValueKind == JsonValueKind.Number ? r.GetDouble() : 0;
                        AddRegion(center, radius, text);
                        break;
                    case "arrow":
                        if (TryPoint(p, "world", out var at)) AddRegion(at, 0, text);
                        break;
                }
            }
        }

        static bool TryPoint(JsonElement payload, string name, out Point3d point)
        {
            point = Point3d.Origin;
            if (!payload.TryGetProperty(name, out var v) || v.ValueKind != JsonValueKind.Array || v.GetArrayLength() < 2) return false;
            double z = v.GetArrayLength() > 2 ? v[2].GetDouble() : 0;
            point = new Point3d(v[0].GetDouble(), v[1].GetDouble(), z);
            return true;
        }

        // Ribbon highlight and drawing markers removed (step changed, Clear, APEX gone).
        public void Clear()
        {
            Ribbon.ClearHighlight();
            var tm = TransientManager.CurrentTransientManager;
            foreach (var e in transients)
            {
                try { tm.EraseTransient(e, new IntegerCollection()); }
                catch (System.Exception) { /* the drawing was closed */ }
                e.Dispose();
            }
            transients.Clear();
        }

        // The size a marker is measured against: the drawing's extent, else the view's height.
        static double Size(Autodesk.AutoCAD.ApplicationServices.Document doc)
        {
            var db = doc.Database;
            double size = 0;
            try
            {
                var min = db.Extmin;
                var max = db.Extmax;
                if (min.X <= max.X && min.Y <= max.Y) size = Math.Max(max.X - min.X, max.Y - min.Y);
            }
            catch (System.Exception) { }
            if (size <= 0 || size > 1e15)
                using (var view = doc.Editor.GetCurrentView()) size = view.Height;
            return size;
        }

        // Circle and label at drawing coordinates, at least MinMarkerFraction of the drawing's size.
        void AddRegion(Point3d center, double radius, string text)
        {
            var doc = AcApp.DocumentManager.MdiActiveDocument;
            if (doc == null) return;
            radius = Math.Max(Math.Max(radius, Size(doc) * MinMarkerFraction), 1e-6);
            Add(new Circle(center, Vector3d.ZAxis, radius) { Color = GeometryColor });
            Add(new Circle(center, Vector3d.ZAxis, radius * 1.02) { Color = GeometryColor });   // a bolder ring
            if (string.IsNullOrEmpty(text)) return;
            Add(new DBText
            {
                Position = center + new Vector3d(radius * 0.8, radius * 0.8, 0),
                Height = radius * 0.4,
                TextString = text,
                Color = GeometryColor,
            });
        }

        void Add(Entity e)
        {
            TransientManager.CurrentTransientManager.AddTransient(
                e, TransientDrawingMode.DirectTopmost, 128, new IntegerCollection());
            transients.Add(e);
        }
    }
}
