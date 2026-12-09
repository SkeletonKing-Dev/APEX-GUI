// The connection to APEX and the plugin's log (see Link.h).
#import "Link.h"
#import "Format.h"
#include <arpa/inet.h>
#include <fcntl.h>
#include <netdb.h>
#include <poll.h>
#include <sys/socket.h>
#include <unistd.h>
#include <cerrno>
#include <chrono>

namespace apex {

// ----- log ---------------------------------------------------------------------------------------

namespace log {

std::function<void(NSString*)> Forward;
std::function<void(NSString*)> CommandLine;

static std::mutex gate;
static std::atomic<int> current{Info};
static bool fromEnv = false;
static NSString* file = nil;
static const long long FileBytes = 1000000;
static const int FileCopies = 3;

NSString* Folder() {
    NSString* configured = NSProcessInfo.processInfo.environment[@"APEX_LOG_DIR"];
    if (configured.length) return configured;
    return [NSHomeDirectory() stringByAppendingPathComponent:@"Library/Logs/APEX-GUI"];
}

NSString* File() { return file; }

static int Parse(NSString* name) {
    NSString* n = name.uppercaseString;
    if ([n isEqualToString:@"DEBUG"]) return Debug;
    if ([n isEqualToString:@"INFO"]) return Info;
    if ([n isEqualToString:@"WARN"] || [n isEqualToString:@"WARNING"]) return Warn;
    if ([n isEqualToString:@"ERROR"] || [n isEqualToString:@"CRITICAL"]) return Error;
    return 0;
}

static NSString* Name(int level) {
    switch (level) {
        case Debug: return @"DEBUG";
        case Info: return @"INFO";
        case Warn: return @"WARN";
        default: return @"ERROR";
    }
}

int FromSpec(NSString* spec) {
    NSMutableDictionary<NSString*, NSNumber*>* found = [NSMutableDictionary dictionary];
    for (NSString* raw in [spec ?: @"" componentsSeparatedByString:@","]) {
        NSString* part = [raw stringByTrimmingCharactersInSet:NSCharacterSet.whitespaceCharacterSet];
        NSRange eq = [part rangeOfString:@"="];
        NSString* key = eq.location != NSNotFound ? [part substringToIndex:eq.location] : @"";
        NSString* name = eq.location != NSNotFound ? [part substringFromIndex:eq.location + 1] : part;
        key = [key stringByTrimmingCharactersInSet:NSCharacterSet.whitespaceCharacterSet];
        int level = Parse([name stringByTrimmingCharactersInSet:NSCharacterSet.whitespaceCharacterSet]);
        if (level) found[key] = @(level);
    }
    for (NSString* key in @[@"autocad", @"plugins", @""]) if (found[key]) return found[key].intValue;
    return 0;
}

void Setup() {
    int env = FromSpec(NSProcessInfo.processInfo.environment[@"APEX_LOG_LEVEL"]);
    fromEnv = env != 0;
    current = env ? env : Info;
    NSString* folder = Folder();
    if ([NSFileManager.defaultManager createDirectoryAtPath:folder withIntermediateDirectories:YES attributes:nil error:nil])
        file = [folder stringByAppendingPathComponent:@"autocad-plugin.log"];
}

void ApplyConfig(NSDictionary* message) {
    if (fromEnv) return;
    id levels = message[@"levels"];
    if (![levels isKindOfClass:NSDictionary.class]) return;
    id value = levels[@"autocad"];
    int level = [value isKindOfClass:NSString.class] ? Parse(value) : 0;
    if (!level || level == current) return;
    current = level;
    Write(Info, @"plugin", [@"log level set by APEX: " stringByAppendingString:Name(level)]);
}

static NSString* Line(NSDate* t, int level, NSString* source, NSString* text) {
    static NSDateFormatter* format = [] {
        NSDateFormatter* f = [NSDateFormatter new];
        f.locale = [NSLocale localeWithLocaleIdentifier:@"en_US_POSIX"];
        f.dateFormat = @"yyyy-MM-dd HH:mm:ss.SSS";
        return f;
    }();
    NSArray<NSString*>* lines = [[text stringByReplacingOccurrencesOfString:@"\r\n" withString:@"\n"]
                                 componentsSeparatedByString:@"\n"];
    NSString* head;
    @synchronized (format) { head = [format stringFromDate:t]; }
    NSMutableString* sb = [NSMutableString stringWithFormat:@"%@ | %-5s | %-16s | %@", head,
                           Name(level).UTF8String, source.UTF8String, lines[0]];
    for (NSUInteger i = 1; i < lines.count; ++i) [sb appendFormat:@"\n    %@", lines[i]];
    return sb;
}

static void WriteFile(NSString* line) {
    if (!file) return;
    std::lock_guard<std::mutex> lock(gate);
    NSFileManager* fm = NSFileManager.defaultManager;
    NSDictionary* info = [fm attributesOfItemAtPath:file error:nil];
    if (info && [info fileSize] >= (unsigned long long)FileBytes) {
        for (int i = FileCopies - 1; i >= 1; --i) {
            NSString* from = [file stringByAppendingFormat:@".%d", i], *to = [file stringByAppendingFormat:@".%d", i + 1];
            [fm removeItemAtPath:to error:nil];
            [fm moveItemAtPath:from toPath:to error:nil];
        }
        NSString* first = [file stringByAppendingString:@".1"];
        [fm removeItemAtPath:first error:nil];
        [fm moveItemAtPath:file toPath:first error:nil];
    }
    NSData* data = [[line stringByAppendingString:@"\n"] dataUsingEncoding:NSUTF8StringEncoding];
    NSFileHandle* h = [NSFileHandle fileHandleForWritingAtPath:file];
    if (!h) { [data writeToFile:file atomically:NO]; return; }
    [h seekToEndOfFile];
    [h writeData:data];
    [h closeFile];
}

void Write(Level level, NSString* module, NSString* message) {
    if (level < current) return;
    @autoreleasepool {
        NSString* source = [@"autocad/" stringByAppendingString:module];
        WriteFile(Line([NSDate date], level, source, message ?: @""));
        if (level >= Warn && CommandLine) {
            NSString* shown = [NSString stringWithFormat:@"APEX %@: %@", Name(level), message];
            if (NSThread.isMainThread) CommandLine(shown);
            else dispatch_async(dispatch_get_main_queue(), ^{ if (CommandLine) CommandLine(shown); });
        }
        if (Forward)
            Forward(Json(@{@"platform": @"autocad", @"op": @"log", @"ts": @(NowNs()), @"level": Name(level),
                           @"source": source, @"message": message ?: @""}));
    }
}

}  // namespace log

// ----- link --------------------------------------------------------------------------------------

static const size_t MaxQueued = 10000;
static const size_t MaxLine = 4 * 1024 * 1024;   // a frame larger than this is not a frame

Link::Link(std::string host, int port) : host_(std::move(host)), port_(port) {}

Link::~Link() { Stop(); }

void Link::Start() { thread_ = std::thread([this] { Run(); }); }

void Link::Stop() {
    stop_ = true;
    wake_.notify_all();
    if (thread_.joinable()) thread_.join();
}

void Link::Send(const std::string& line) {
    {
        std::lock_guard<std::mutex> lock(mutex_);
        if (outbox_.size() >= MaxQueued) return;
        outbox_.push_back(line);
    }
    wake_.notify_all();
}

void Link::SendTransient(const std::string& line) {
    if (connected_) Send(line);
}

size_t Link::Queued() {
    std::lock_guard<std::mutex> lock(mutex_);
    return outbox_.size();
}

std::vector<std::string> Link::Take() {
    std::lock_guard<std::mutex> lock(mutex_);
    std::vector<std::string> out;
    out.swap(inbox_);
    return out;
}

void Link::Push(const std::string& item) {
    std::lock_guard<std::mutex> lock(mutex_);
    inbox_.push_back(item);
}

void Link::Sleep(int ms) {
    std::unique_lock<std::mutex> lock(mutex_);
    wake_.wait_for(lock, std::chrono::milliseconds(ms), [this] { return stop_.load(); });
}

void Link::Run() {
    bool downReported = false;   // report an unreachable APEX once, not every retry
    NSString* where = [NSString stringWithFormat:@"%s:%d", host_.c_str(), port_];
    while (!stop_) {
        bool opened = Session();
        if (stop_) break;
        if (opened) {
            downReported = false;
            LogInfo(@"link", @"disconnected from APEX; retrying every 1 s");
        } else if (!downReported) {
            downReported = true;
            LogInfo(@"link", [NSString stringWithFormat:@"APEX not reachable at %@; retrying every 1 s", where]);
        }
        Sleep(1000);
    }
}

static int Open(const std::string& host, int port) {
    addrinfo hints = {}, *found = nullptr;
    hints.ai_family = AF_INET;
    hints.ai_socktype = SOCK_STREAM;
    if (getaddrinfo(host.c_str(), std::to_string(port).c_str(), &hints, &found) != 0 || !found) return -1;
    int fd = socket(found->ai_family, found->ai_socktype, found->ai_protocol);
    if (fd < 0) { freeaddrinfo(found); return -1; }
    int one = 1;
    setsockopt(fd, SOL_SOCKET, SO_NOSIGPIPE, &one, sizeof(one));
    fcntl(fd, F_SETFL, fcntl(fd, F_GETFL) | O_NONBLOCK);
    int result = connect(fd, found->ai_addr, found->ai_addrlen);
    freeaddrinfo(found);
    if (result != 0 && errno != EINPROGRESS) { close(fd); return -1; }
    pollfd p = {fd, POLLOUT, 0};
    int error = 0;
    socklen_t length = sizeof(error);
    if (poll(&p, 1, 2000) <= 0 || getsockopt(fd, SOL_SOCKET, SO_ERROR, &error, &length) != 0 || error) {
        close(fd);
        return -1;
    }
    return fd;
}

bool Link::Session() {
    int fd = Open(host_, port_);
    if (fd < 0) return false;
    LogInfo(@"link", [NSString stringWithFormat:@"connected to APEX at %s:%d, sending %zu queued lines",
                      host_.c_str(), port_, Queued()]);
    connected_ = true;
    Push("+");
    std::string incoming;
    bool alive = true;
    bool partial = false;   // the pending line is partly written
    while (alive && !stop_) {
        bool writing;
        {
            std::lock_guard<std::mutex> lock(mutex_);
            if (pending_.empty() && !outbox_.empty()) {
                pending_ = outbox_.front() + "\n";
                outbox_.pop_front();
                partial = false;
            }
            writing = !pending_.empty();
        }
        pollfd p = {fd, (short)(POLLIN | (writing ? POLLOUT : 0)), 0};
        if (poll(&p, 1, 100) < 0) { if (errno != EINTR) alive = false; continue; }
        if (p.revents & (POLLERR | POLLNVAL)) { alive = false; continue; }
        if (p.revents & (POLLIN | POLLHUP)) {
            char buffer[16384];
            ssize_t n = recv(fd, buffer, sizeof(buffer), 0);
            if (n == 0) { alive = false; continue; }
            if (n < 0) { if (errno != EAGAIN && errno != EINTR) alive = false; }
            else {
                incoming.append(buffer, (size_t)n);
                size_t end;
                while ((end = incoming.find('\n')) != std::string::npos) {
                    std::string line = incoming.substr(0, end);
                    incoming.erase(0, end + 1);
                    if (!line.empty() && line.back() == '\r') line.pop_back();
                    if (!line.empty() && line != "+" && line != "-") Push(line);
                }
                if (incoming.size() > MaxLine) {
                    LogWarn(@"link", @"line from APEX too long; reconnecting");
                    alive = false;
                }
            }
        }
        if (alive && writing && (p.revents & POLLOUT)) {
            std::lock_guard<std::mutex> lock(mutex_);
            ssize_t sent = send(fd, pending_.data(), pending_.size(), 0);
            if (sent > 0) { pending_.erase(0, (size_t)sent); partial = !pending_.empty(); }
            else if (sent < 0 && errno != EAGAIN && errno != EINTR) alive = false;
        }
    }
    close(fd);
    {
        std::lock_guard<std::mutex> lock(mutex_);
        if (partial) pending_.clear();   // half a line cannot be sent on the next connection
    }
    connected_ = false;
    Push("-");
    return true;
}

}  // namespace apex
