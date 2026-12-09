using System;
using System.Collections.Concurrent;
using System.IO;
using System.Net.Sockets;
using System.Text;
using System.Threading;

namespace Cangi
{
    // Sends event lines to the hub and passes received frame lines to onFrame (worker thread). Lines sent
    // while APEX is away are queued and sent on the next connection; SendTransient drops them instead (a
    // click in the dock means nothing later). OnConnected and OnDisconnected run on the worker thread.
    public class Link : IDisposable
    {
        readonly string host;
        readonly int port;
        readonly Action<string> onFrame;
        readonly BlockingCollection<string> outbox = new BlockingCollection<string>(10000);
        readonly Thread thread;
        volatile bool stop;
        volatile bool connected;
        string pending;

        public Action OnConnected;
        public Action OnDisconnected;

        public bool Connected => connected;

        public Link(string host, int port, Action<string> onFrame)
        {
            this.host = host;
            this.port = port;
            this.onFrame = onFrame;
            thread = new Thread(Run) { IsBackground = true, Name = "cangi-link" };
        }

        public void Start() { thread.Start(); }

        public void Send(string json) { outbox.TryAdd(json); }

        public void SendTransient(string json)
        {
            if (connected) outbox.TryAdd(json);
        }

        public void Dispose()
        {
            stop = true;
            outbox.CompleteAdding();
        }

        void Run()
        {
            bool wasConnected = false;
            bool downReported = false;   // report an unreachable APEX once, not every retry
            while (!stop)
            {
                try
                {
                    Session(ref wasConnected);
                }
                catch (SocketException ex)
                {
                    if (!downReported)
                        Log.Info("link", "APEX not reachable at " + host + ":" + port + " (" + ex.SocketErrorCode + "); retrying every 1 s");
                    downReported = true;
                }
                catch (System.Exception ex)
                {
                    if (!stop) Log.Warn("link", "connection error", ex);
                }
                if (connected)
                {
                    connected = false;
                    try { OnDisconnected?.Invoke(); } catch (System.Exception ex) { Log.Warn("link", "disconnect handler failed", ex); }
                }
                if (wasConnected)
                {
                    wasConnected = false;
                    downReported = false;
                    if (!stop) Log.Info("link", "disconnected from APEX; retrying every 1 s");
                }
                if (!stop) Thread.Sleep(1000);
            }
        }

        void Session(ref bool opened)
        {
            using (var client = new TcpClient(host, port))
            {
                opened = true;
                Log.Info("link", "connected to APEX at " + host + ":" + port + ", sending " + outbox.Count + " queued lines");
                var stream = client.GetStream();
                bool readerDone = false;
                var reader = new Thread(() =>
                {
                    try
                    {
                        using (var r = new StreamReader(stream, new UTF8Encoding(false), false, 4096, true))
                        {
                            string line;
                            while ((line = r.ReadLine()) != null) onFrame(line);
                        }
                    }
                    catch (System.Exception ex)
                    {
                        if (!stop) Log.Debug("link", "reader stopped: " + ex.Message);
                    }
                    readerDone = true;
                }) { IsBackground = true, Name = "cangi-link-read" };
                reader.Start();
                connected = true;
                try { OnConnected?.Invoke(); } catch (System.Exception ex) { Log.Warn("link", "connect handler failed", ex); }

                using (var w = new StreamWriter(stream, new UTF8Encoding(false), 4096, true) { AutoFlush = true, NewLine = "\n" })
                {
                    while (!stop && !readerDone)
                    {
                        if (pending == null && !outbox.TryTake(out pending, 200)) continue;
                        w.WriteLine(pending);
                        pending = null;
                    }
                }
            }
        }
    }
}
