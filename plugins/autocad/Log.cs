using System;
using System.Collections.Generic;
using System.IO;
using System.Text;
using System.Text.Json;

namespace Cangi
{
    // Logging in the same format as APEX (see src/cangi/logs.py):
    //   2026-12-07 16:42:10.123 | WARN  | autocad/link     | connection refused, retrying
    // Lines go to autocad-plugin.log in the APEX log folder (APEX_LOG_DIR, else
    // %LOCALAPPDATA%\APEX-GUI\Logs), to the debugger output, to AutoCAD's command line (warnings
    // and errors, through CommandLine) and to APEX as {"op": "log"} messages (through Forward).
    // Level: APEX_LOG_LEVEL ("DEBUG" or "INFO,autocad=DEBUG"), else what APEX sends on connect, else INFO.
    public static class Log
    {
        public enum Level { Debug = 10, Info = 20, Warn = 30, Error = 40 }

        const string Component = "autocad";
        const long FileBytes = 1_000_000;
        const int FileCopies = 3;

        static readonly object Gate = new object();
        static Level current = Level.Info;
        static bool fromEnv;
        static string file;

        // Sends one JSON line to APEX (Link.Send). Set once the link exists.
        public static Action<string> Forward;
        // Shows a line on AutoCAD's command line (must marshal to the UI thread itself).
        public static Action<string> CommandLine;

        public static string File => file;

        public static string Folder()
        {
            string configured = Environment.GetEnvironmentVariable("APEX_LOG_DIR");
            if (!string.IsNullOrEmpty(configured)) return configured;
            return Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), "APEX-GUI", "Logs");
        }

        // This plugin's level from a spec: "autocad=" entry, then "plugins=", then the bare default.
        public static Level? FromSpec(string spec)
        {
            var found = new Dictionary<string, Level>();
            foreach (string raw in (spec ?? "").Split(','))
            {
                string part = raw.Trim();
                int eq = part.IndexOf('=');
                string key = eq >= 0 ? part.Substring(0, eq).Trim() : "";
                string name = (eq >= 0 ? part.Substring(eq + 1) : part).Trim().ToUpperInvariant();
                Level? level = Parse(name);
                if (level.HasValue) found[key] = level.Value;
            }
            foreach (string key in new[] { Component, "plugins", "" })
                if (found.TryGetValue(key, out var level)) return level;
            return null;
        }

        static Level? Parse(string name)
        {
            switch (name)
            {
                case "DEBUG": return Level.Debug;
                case "INFO": return Level.Info;
                case "WARN": case "WARNING": return Level.Warn;
                case "ERROR": case "CRITICAL": return Level.Error;
                default: return null;
            }
        }

        static string Name(Level level)
        {
            switch (level)
            {
                case Level.Debug: return "DEBUG";
                case Level.Info: return "INFO";
                case Level.Warn: return "WARN";
                default: return "ERROR";
            }
        }

        public static void Setup()
        {
            Level? env = FromSpec(Environment.GetEnvironmentVariable("APEX_LOG_LEVEL"));
            fromEnv = env.HasValue;
            current = env ?? Level.Info;
            try
            {
                string folder = Folder();
                Directory.CreateDirectory(folder);
                file = Path.Combine(folder, "autocad-plugin.log");
            }
            catch (System.Exception)
            {
                file = null;
            }
        }

        // log_config from APEX: use its level unless APEX_LOG_LEVEL set one.
        public static void ApplyConfig(JsonElement root)
        {
            if (fromEnv) return;
            if (!root.TryGetProperty("levels", out var levels) || levels.ValueKind != JsonValueKind.Object) return;
            if (!levels.TryGetProperty(Component, out var value) || value.ValueKind != JsonValueKind.String) return;
            Level? level = Parse(value.GetString().ToUpperInvariant());
            if (!level.HasValue || level.Value == current) return;
            current = level.Value;
            Info("plugin", "log level set by APEX: " + Name(current));
        }

        public static void Debug(string module, string message) { Write(Level.Debug, module, message, null); }
        public static void Info(string module, string message) { Write(Level.Info, module, message, null); }
        public static void Warn(string module, string message, System.Exception ex = null) { Write(Level.Warn, module, message, ex); }
        public static void Error(string module, string message, System.Exception ex = null) { Write(Level.Error, module, message, ex); }

        static string Line(DateTime t, Level level, string source, string text, bool withDate)
        {
            string[] lines = text.Replace("\r\n", "\n").Split('\n');
            var sb = new StringBuilder();
            sb.Append(t.ToString(withDate ? "yyyy-MM-dd HH:mm:ss.fff" : "HH:mm:ss.fff"));
            sb.Append(" | ").Append(Name(level).PadRight(5)).Append(" | ").Append(source.PadRight(16)).Append(" | ");
            sb.Append(lines[0]);
            for (int i = 1; i < lines.Length; i++) sb.Append("\n    ").Append(lines[i]);
            return sb.ToString();
        }

        static void Write(Level level, string module, string message, System.Exception ex)
        {
            if (level < current) return;
            string text = ex == null ? message : message + "\n" + ex;
            string source = Component + "/" + module;
            DateTime now = DateTime.Now;
            try
            {
                System.Diagnostics.Debug.WriteLine(Line(now, level, source, text, false));
                WriteFile(Line(now, level, source, text, true));
                if (level >= Level.Warn) CommandLine?.Invoke("APEX " + Name(level) + ": " + message);
                Forward?.Invoke(JsonSerializer.Serialize(new Dictionary<string, object>
                {
                    ["platform"] = Component,
                    ["op"] = "log",
                    ["ts"] = (DateTime.UtcNow.Ticks - DateTime.UnixEpoch.Ticks) * 100L,
                    ["level"] = Name(level),
                    ["source"] = source,
                    ["message"] = text,
                }));
            }
            catch (System.Exception)
            {
                // Logging must never break the plugin.
            }
        }

        static void WriteFile(string line)
        {
            if (file == null) return;
            lock (Gate)
            {
                var info = new FileInfo(file);
                if (info.Exists && info.Length >= FileBytes)
                {
                    for (int i = FileCopies - 1; i >= 1; i--)
                        if (System.IO.File.Exists(file + "." + i)) System.IO.File.Move(file + "." + i, file + "." + (i + 1), true);
                    System.IO.File.Move(file, file + ".1", true);
                }
                System.IO.File.AppendAllText(file, line + "\n", new UTF8Encoding(false));
            }
        }
    }
}
