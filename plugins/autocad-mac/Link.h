// The connection to APEX and the plugin's log, as Link.cs and Log.cs in plugins/autocad.
#pragma once
#import <Foundation/Foundation.h>
#include <atomic>
#include <condition_variable>
#include <deque>
#include <functional>
#include <mutex>
#include <string>
#include <thread>
#include <vector>

namespace apex {

// Logging in the same format as APEX (src/cangi/logs.py):
//   2026-12-08 16:42:10.123 | WARN  | autocad/link     | connection refused, retrying
// Lines go to autocad-plugin.log in the APEX log folder (APEX_LOG_DIR, else ~/Library/Logs/APEX-GUI), to
// AutoCAD's command line (warnings and errors, through CommandLine) and to APEX as {"op": "log"} messages
// (through Forward). Level: APEX_LOG_LEVEL ("DEBUG" or "INFO,autocad=DEBUG"), else what APEX sends on
// connect, else INFO. Safe from any thread.
namespace log {
enum Level { Debug = 10, Info = 20, Warn = 30, Error = 40 };
void Setup();
NSString* Folder();
NSString* File();                                     // nil when the folder is not writable
int FromSpec(NSString* spec);                         // 0 when the spec names no level for this plugin
void ApplyConfig(NSDictionary* message);              // {"op": "log_config", "levels": {"autocad": "DEBUG"}}
void Write(Level level, NSString* module, NSString* message);
extern std::function<void(NSString*)> Forward;        // one JSON line to APEX
extern std::function<void(NSString*)> CommandLine;    // a line on AutoCAD's command line (main thread)
}  // namespace log

inline void LogDebug(NSString* module, NSString* message) { log::Write(log::Debug, module, message); }
inline void LogInfo(NSString* module, NSString* message) { log::Write(log::Info, module, message); }
inline void LogWarn(NSString* module, NSString* message) { log::Write(log::Warn, module, message); }
inline void LogError(NSString* module, NSString* message) { log::Write(log::Error, module, message); }

// Sends JSON lines to APEX and collects the lines APEX sends, on its own thread, so AutoCAD's main thread
// never waits for the network. Lines sent while APEX is away are queued and sent on the next connection;
// SendTransient drops them instead (a click in the dock means nothing later). The main thread collects
// received lines and connection changes with Take.
class Link {
public:
    Link(std::string host, int port);
    ~Link();
    void Start();
    void Stop();                                      // joins the thread; call before the plugin unloads
    void Send(const std::string& line);
    void SendTransient(const std::string& line);
    bool Connected() const { return connected_; }
    size_t Queued();
    // Lines received and connection changes ("+": connected, "-": disconnected) since the last call, in order.
    std::vector<std::string> Take();

private:
    void Run();
    bool Session();                                   // false when the connection could not be opened
    void Push(const std::string& item);
    void Sleep(int ms);

    std::string host_;
    int port_;
    std::thread thread_;
    std::mutex mutex_;
    std::condition_variable wake_;
    std::deque<std::string> outbox_;
    std::vector<std::string> inbox_;
    std::string pending_;                             // a line partly written when the connection broke
    std::atomic<bool> stop_{false};
    std::atomic<bool> connected_{false};
};

}  // namespace apex
