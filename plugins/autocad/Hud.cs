using System;
using System.Collections.Generic;
using System.Text.Json;
using Autodesk.AutoCAD.DatabaseServices;
using Autodesk.AutoCAD.Geometry;
using Autodesk.AutoCAD.GraphicsInterface;
using AcApp = Autodesk.AutoCAD.ApplicationServices.Application;

namespace Cangi
{
    // Overlay built on AutoCAD facilities: transient graphics in the drawing. The text of a frame (steps,
    // conversation) is shown in the APEX dock (Dock.cs). Must be used from the UI thread.
    public class Hud
    {
        // AutoCAD colour index 5 (blue), like the FreeCAD HUD; red reads as an AutoCAD error.
        const short HudColor = 5;
        readonly List<Entity> transients = new List<Entity>();

        public void Apply(JsonElement frame)
        {
            Clear();
            if (!frame.TryGetProperty("steps", out var arr) || arr.ValueKind != JsonValueKind.Array) return;
            foreach (var s in arr.EnumerateArray())
            {
                if (!s.TryGetProperty("payload", out var p) || s.GetProperty("kind").GetString() != "arrow") continue;
                if (!p.TryGetProperty("world", out var w) || w.GetArrayLength() < 2) continue;
                string text = p.TryGetProperty("text", out var t) ? t.GetString() : "";
                double z = w.GetArrayLength() > 2 ? w[2].GetDouble() : 0;
                AddMarker(new Point3d(w[0].GetDouble(), w[1].GetDouble(), z), text);
            }
        }

        public void Clear()
        {
            var tm = TransientManager.CurrentTransientManager;
            foreach (var e in transients)
            {
                try { tm.EraseTransient(e, new IntegerCollection()); }
                catch (System.Exception) { /* the drawing was closed */ }
                e.Dispose();
            }
            transients.Clear();
        }

        void AddMarker(Point3d at, string text)
        {
            var doc = AcApp.DocumentManager.MdiActiveDocument;
            if (doc == null) return;
            double h;
            using (var view = doc.Editor.GetCurrentView()) h = view.Height;

            var ring = new Circle(at, Vector3d.ZAxis, h * 0.02) { ColorIndex = HudColor };
            Add(ring);
            if (string.IsNullOrEmpty(text)) return;
            var label = new DBText
            {
                Position = at + new Vector3d(h * 0.03, 0, 0),
                Height = h * 0.02,
                TextString = text,
                ColorIndex = HudColor,
            };
            Add(label);
        }

        void Add(Entity e)
        {
            TransientManager.CurrentTransientManager.AddTransient(
                e, TransientDrawingMode.DirectTopmost, 128, new IntegerCollection());
            transients.Add(e);
        }
    }
}
