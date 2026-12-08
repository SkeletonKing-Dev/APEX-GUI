// AutoCAD for Mac plugin for APEX, the native (ObjectARX) twin of plugins/autocad/Plugin.cs: AutoCAD for Mac
// cannot load .NET plugins. Talks to APEX over TCP as JSON lines, the same messages as the Windows plugin:
//   to APEX:   events (ObjectAppended / ObjectModified / ObjectErased / ObjectUnerased, commands, documents),
//              {"op": "cad_commands"} (the Tool Sets and menu commands) and {"op": "cad_state"} (the open
//              drawings) on connect and after changes, {"op": "guide"} from the APEX palette (ask_audio:
//              push-to-talk, Voice.mm), logs;
//   from APEX: overlay frames (steps: chat, panel, highlight, arrow, region) and log_config.
// Load ApexAutoCAD.bundle with APPLOAD (or ARX > Load). Commands: APEX, APEXASK, APEXGUIDE, APEXVOICE,
// APEXCOMMANDS, APEXDOCKSTATE.
#import "Apex.h"
#include <algorithm>
#include <set>

using namespace apex;

namespace {

const double StateDelay = 0.4;   // cad_state is sent this long after the last change
const double PollInterval = 1.0; // the drawings, command, selection and modes are checked this often
const double TickInterval = 0.2;
const ACHAR* const Group = L"APEX_GUIDE";

Link* link = nullptr;
Hud hud;
ApexDock* dock = nil;
ApexVoice* voice = nil;
NSTimer* timer = nil;
NSArray<ApexButton*>* buttons = @[];
NSDictionary<NSString*, NSArray<NSString*>*>* aliases = @{};
bool commandsSent = false, dirty = false, stateRetry = false;
NSDate* lastChange = [NSDate distantPast];
NSDate* lastPoll = [NSDate distantPast];
NSString* look = @"";
long long lastSeq = -1;
NSString* host = @"127.0.0.1";
int port = 8765;
std::set<AcDbDatabase*> hooked;

void Send(NSDictionary* message, bool transient = false) {
    if (!link) return;
    NSMutableDictionary* m = [message mutableCopy];
    m[@"platform"] = @"autocad";
    NSString* line = Json(m);
    if (!line.length) return;
    if (transient) link->SendTransient(line.UTF8String);
    else link->Send(line.UTF8String);
}

// From the palette: {"op": "guide", "action": "ask" | "ask_audio" | "next" | "back" | "stop" | "clear" | "goto", ...}.
void Guide(NSString* action, NSDictionary* extra) {
    NSMutableDictionary* message = [@{@"op": @"guide", @"action": action} mutableCopy];
    if (extra) [message addEntriesFromDictionary:extra];
    Send(message, true);
}

void MarkDirty() {
    dirty = true;
    lastChange = [NSDate date];
}

void Emit(NSString* kind, NSString* ident, NSString* type, NSString* cmd = @"") {
    Send(@{@"ts": @(NowNs()), @"kind": kind, @"id": ident ?: @"", @"type": type ?: @"", @"props": @{}, @"cmd": cmd ?: @""});
}

// Drawing objects only (not layers, dictionaries...). The geometry is read later, with the state.
void EmitObject(NSString* kind, const AcDbObject* o) {
    if (!o || !AcDbEntity::cast(o)) return;
    Emit(kind, HandleOf(o), TypeName(o));
    MarkDirty();
}

// The command aliases (acad.pgp as AutoCAD finds it) for "or type REC".
void ReadAliases() {
    AcString found;
    if (acedFindFile(L"acad.pgp", found) != RTNORM) return;
    NSString* text = [NSString stringWithContentsOfFile:Str(found.kwszPtr()) encoding:NSUTF8StringEncoding error:nil];
    if (!text) text = [NSString stringWithContentsOfFile:Str(found.kwszPtr()) encoding:NSISOLatin1StringEncoding error:nil];
    if (text) aliases = ReadPgp(text);
}

// "AutoCAD 2027 for Mac": APEX words its AutoCAD prompt for the Mac (Tool Sets and menus, no ribbon).
NSString* Version() { return Product(); }

void ReadButtons() {
    if (buttons.count) return;
    buttons = ReadCatalog(NSBundle.mainBundle.resourcePath);
    if (!aliases.count) ReadAliases();
}

void SendCommands() {
    if (!link || !link->Connected()) return;
    @try {
        ReadButtons();
        Send(CommandsMessage(buttons, Version()));
        LogDebug(@"toolsets", [NSString stringWithFormat:@"sent %lu Tool Sets and menu commands", (unsigned long)buttons.count]);
    } @catch (NSException* ex) {
        LogWarn(@"toolsets", [@"could not read the Tool Sets and menus: " stringByAppendingString:ex.reason ?: @""]);
    }
    commandsSent = true;   // do not retry every tick
}

void SendState(NSString* reason) {
    @try {
        NSDictionary* state = ReadState();
        if (!state) {            // a drawing is busy: the next tick tries again
            stateRetry = true;
            return;
        }
        dirty = stateRetry = false;
        Send(@{@"op": @"cad_state", @"reason": reason, @"state": state});
    } @catch (NSException* ex) {
        dirty = false;
        LogWarn(@"state", [@"could not read the drawing: " stringByAppendingString:ex.reason ?: @""]);
    }
}

ApexDock* EnsureDock() {
    if (dock) return dock;
    @try {
        dock = [[ApexDock alloc] initWithGuide:^(NSString* action, NSDictionary* extra) { Guide(action, extra); }
                                          host:host port:port];
        [dock setConnected:link && link->Connected()];
    } @catch (NSException* ex) {
        LogError(@"dock", [@"could not create the APEX palette: " stringByAppendingString:ex.reason ?: @""]);
        return dock;
    }
    @try {
        voice = [[ApexVoice alloc] initWithDock:dock send:^(NSString* audio) { Guide(@"ask_audio", @{@"audio": audio}); }];
    } @catch (NSException* ex) {
        LogWarn(@"voice", [@"push-to-talk is not available: " stringByAppendingString:ex.reason ?: @""]);
    }
    return dock;
}

// ----- connection ------------------------------------------------------------------------------------

void Connected() {
    [EnsureDock() setConnected:YES];
    commandsSent = false;
    SendCommands();
    SendState(@"connect");
    if (stateRetry) dirty = true;
}

void Disconnected() {
    [EnsureDock() setConnected:NO];
    [voice cancel];   // nothing to send it to
    hud.Clear();      // no highlight or marker left on screen while APEX is away
}

// ----- frames from APEX ------------------------------------------------------------------------------

void HandleFrame(NSDictionary* frame) {
    id seq = frame[@"seq"];
    if ([seq isKindOfClass:NSNumber.class]) {
        if ([seq longLongValue] == lastSeq) return;
        lastSeq = [seq longLongValue];
    }
    NSDictionary* chat = nil;
    NSArray<NSString*>* lines = nil;
    NSString* tool = nil;
    ReadFrame(frame, &chat, &lines, &tool);
    NSString* where = @"";
    if (tool) {
        ReadButtons();
        where = Where(buttons, tool, aliases);
    }
    [EnsureDock() applyChat:chat lines:lines where:where];
    @try {
        hud.Apply(frame, buttons, tool);
    } @catch (NSException* ex) {
        LogWarn(@"hud", [@"could not mark the drawing: " stringByAppendingString:ex.reason ?: @""]);
    }
}

void OnLine(const std::string& line) {
    if (line == "+") { Connected(); return; }
    if (line == "-") { Disconnected(); return; }
    NSData* data = [NSData dataWithBytes:line.data() length:line.size()];
    NSError* error = nil;
    id parsed = [NSJSONSerialization JSONObjectWithData:data options:0 error:&error];
    if (![parsed isKindOfClass:NSDictionary.class]) {
        LogWarn(@"link", [@"bad frame from APEX: " stringByAppendingString:error.localizedDescription ?: @"not an object"]);
        return;
    }
    NSString* op = [parsed[@"op"] isKindOfClass:NSString.class] ? parsed[@"op"] : @"";
    @try {
        if ([op isEqualToString:@"log_config"]) log::ApplyConfig(parsed);
        else if ([op isEqualToString:@"overlay"]) HandleFrame(parsed);
    } @catch (NSException* ex) {
        LogError(@"dock", [@"could not show the frame: " stringByAppendingString:ex.reason ?: @""]);
    }
}

// What the link received since the last call, handled on the main thread.
void Pump() {
    if (!link) return;
    for (const std::string& line : link->Take()) OnLine(line);
}

// cad_state after changes (once they settle) and when the drawing, command, selection or modes change.
void Tick() {
    @autoreleasepool {
        Pump();
        @try {
            [voice tick];
        } @catch (NSException* ex) {
            LogDebug(@"voice", [@"tick: " stringByAppendingString:ex.reason ?: @""]);
        }
        if (!link || !link->Connected()) return;
        @try {
            if (!commandsSent) SendCommands();
            NSDate* now = [NSDate date];
            if ([now timeIntervalSinceDate:lastPoll] >= PollInterval) {
                lastPoll = now;
                NSString* current = Look();
                if (![current isEqualToString:look]) {
                    look = current;
                    MarkDirty();
                }
            }
            if (dirty && [now timeIntervalSinceDate:lastChange] >= StateDelay) SendState(@"change");
        } @catch (NSException* ex) {
            LogDebug(@"state", [@"tick: " stringByAppendingString:ex.reason ?: @""]);
        }
    }
}

// ----- events to APEX --------------------------------------------------------------------------------

class DatabaseEvents : public AcDbDatabaseReactor {
public:
    void objectAppended(const AcDbDatabase*, const AcDbObject* o) override { EmitObject(@"ObjectAppended", o); }
    void objectModified(const AcDbDatabase*, const AcDbObject* o) override {
        if (o && !o->isErased()) EmitObject(@"ObjectModified", o);
    }
    // Erased also reports an unerase (undo of an erase, redo of a draw): that object is back.
    void objectErased(const AcDbDatabase*, const AcDbObject* o, Adesk::Boolean erased) override {
        EmitObject(erased ? @"ObjectErased" : @"ObjectUnerased", o);
    }
    void objectUnAppended(const AcDbDatabase*, const AcDbObject* o) override { EmitObject(@"ObjectErased", o); }
    void objectReAppended(const AcDbDatabase*, const AcDbObject* o) override { EmitObject(@"ObjectUnerased", o); }
} databaseEvents;

void Hook(AcApDocument* d) {
    if (!d || !d->database() || hooked.count(d->database())) return;
    hooked.insert(d->database());
    d->database()->addReactor(&databaseEvents);
}

void Unhook(AcApDocument* d) {
    if (!d || !hooked.count(d->database())) return;
    d->database()->removeReactor(&databaseEvents);
    hooked.erase(d->database());
}

class DocumentEvents : public AcApDocManagerReactor {
public:
    void documentCreated(AcApDocument* d) override {
        Emit(@"DocumentCreated", DrawingName(d), @"document");
        Hook(d);
        MarkDirty();
    }
    void documentActivated(AcApDocument* d) override {
        if (!d) return;
        Emit(@"DocumentActivated", DrawingName(d), @"document");
        Hook(d);
        MarkDirty();
    }
    void documentToBeDestroyed(AcApDocument* d) override {
        Emit(@"DocumentToBeDestroyed", DrawingName(d), @"document");
        hud.Clear();   // its transients belong to that drawing's views
        Unhook(d);
        MarkDirty();
    }
} documentEvents;

class EditorEvents : public AcEditorReactor {
    void Ended(const ACHAR* cmd) {
        NSString* name = Str(cmd);
        Emit(@"CommandEnded", name, @"command", name);
        MarkDirty();
    }
public:
    void commandWillStart(const ACHAR* cmd) override {
        NSString* name = Str(cmd);
        Emit(@"CommandWillStart", name, @"command", name);
        MarkDirty();
    }
    void commandEnded(const ACHAR* cmd) override { Ended(cmd); }
    void commandCancelled(const ACHAR* cmd) override { Ended(cmd); }
    void commandFailed(const ACHAR* cmd) override { Ended(cmd); }
} editorEvents;

// ----- commands --------------------------------------------------------------------------------------

// APEX: show the APEX palette.
void ApexCommand() { [EnsureDock() show]; }

// APEXASK: ask APEX from the command line, as from the palette's ask box.
void AskCommand() {
    ApexDock* d = EnsureDock();
    if (!d) return;
    Pump();
    if (!d.connected) {
        Print(@"APEX is not connected.");
        return;
    }
    AcString text;
    if (acedGetString(1, L"\nAsk APEX: ", text) != RTNORM) return;
    NSString* question = [Str(text.kwszPtr()) stringByTrimmingCharactersInSet:NSCharacterSet.whitespaceCharacterSet];
    if (question.length) [d askText:question];
}

// A keyword from the command line; fallback when the user just presses Return.
NSString* Keyword(const ACHAR* prompt, const ACHAR* keywords, NSString* fallback) {
    acedInitGet(0, keywords);
    AcString answer;
    int status = acedGetKword(prompt, answer);
    if (status == RTNONE) return fallback;
    if (status != RTNORM) return nil;
    NSString* s = Str(answer.kwszPtr());
    return s.length ? s : fallback;
}

// APEXGUIDE: the palette's Next / Back / Stop / Clear from the command line.
void GuideCommand() {
    ApexDock* d = EnsureDock();
    if (!d) return;
    NSString* choice = Keyword(L"\nAPEX guide [Next/Back/Stop/Clear] <Next>: ", L"Next Back Stop Clear", @"Next");
    if (!choice) return;
    Pump();
    if (![d press:choice]) Print([NSString stringWithFormat:@"APEX: %@ is not available now.", choice]);
}

// APEXVOICE: Hold to Ask from the command line: Start, then Send (or Cancel). Used by tools/autocad_mac_smoke.py.
void VoiceCommand() {
    EnsureDock();
    if (!voice) return;
    Pump();
    NSString* fallback = voice.recording ? @"Send" : @"Start";
    NSString* prompt = [NSString stringWithFormat:@"\nAPEX voice [Start/Send/Cancel] <%@>: ", fallback];
    NSString* choice = Keyword(W(prompt).c_str(), L"Start Send Cancel", fallback);
    if (!choice) return;
    if ([choice isEqualToString:@"Start"]) {
        if (![voice start]) Print(@"APEX: voice is not available now.");
    } else {
        [voice stop:[choice isEqualToString:@"Send"]];
    }
}

// APEXCOMMANDS: write the Tool Sets and menu commands as cad_commands JSON next to the log.
void CommandsCommand() {
    @try {
        NSArray<ApexButton*>* found = ReadCatalog(NSBundle.mainBundle.resourcePath);
        buttons = found;
        NSString* folder = log::Folder();
        [NSFileManager.defaultManager createDirectoryAtPath:folder withIntermediateDirectories:YES attributes:nil error:nil];
        NSString* path = [folder stringByAppendingPathComponent:@"autocad-mac-commands.json"];
        NSData* data = [NSJSONSerialization dataWithJSONObject:CommandsMessage(found, Version())
                                                       options:NSJSONWritingPrettyPrinted | NSJSONWritingSortedKeys
                                                         error:nil];
        [data writeToFile:path atomically:YES];
        Print([NSString stringWithFormat:@"APEX: %lu Tool Sets and menu commands written to %@", (unsigned long)found.count, path]);
    } @catch (NSException* ex) {
        LogError(@"toolsets", [@"APEXCOMMANDS failed: " stringByAppendingString:ex.reason ?: @""]);
    }
}

// APEXDOCKSTATE: log what the APEX palette and the HUD show (used by tools/autocad_mac_smoke.py).
void DockStateCommand() {
    ApexDock* d = EnsureDock();
    if (!d) return;
    Pump();   // a script runs without idle time: take what APEX sent first
    NSMutableDictionary* shown = [d describe];
    shown[@"highlighted"] = hud.Highlighted();
    shown[@"markers"] = @(hud.Markers());
    if (voice) shown[@"voice"] = [voice describe];
    LogInfo(@"smoke", [@"dock " stringByAppendingString:Json(shown)]);
}

void Start() {
    log::Setup();
    NSDictionary* env = NSProcessInfo.processInfo.environment;
    if ([env[@"CANGI_HOST"] length]) host = env[@"CANGI_HOST"];
    int envPort = [env[@"CANGI_PORT"] intValue];
    if (envPort > 0 && envPort < 65536) port = envPort;
    log::CommandLine = [](NSString* text) { Print(text); };
    link = new Link(host.UTF8String, port);
    log::Forward = [](NSString* line) { if (link) link->Send(line.UTF8String); };
    link->Start();
    LogInfo(@"plugin", [NSString stringWithFormat:@"APEX plugin starting in %@, APEX at %@:%d; log file %@", Product(), host,
                                                  port, log::File() ?: @"not writable"]);

    acDocManager->addReactor(&documentEvents);
    acedEditor->addReactor(&editorEvents);
    for (auto it = acDocManager->getDocumentIterator(); it && !it->done(); it->step()) Hook(it->document());

    acedRegCmds->addCommand(Group, L"APEX", L"APEX", ACRX_CMD_MODAL, ApexCommand);
    acedRegCmds->addCommand(Group, L"APEXASK", L"APEXASK", ACRX_CMD_MODAL, AskCommand);
    acedRegCmds->addCommand(Group, L"APEXGUIDE", L"APEXGUIDE", ACRX_CMD_MODAL, GuideCommand);
    acedRegCmds->addCommand(Group, L"APEXVOICE", L"APEXVOICE", ACRX_CMD_MODAL, VoiceCommand);
    acedRegCmds->addCommand(Group, L"APEXCOMMANDS", L"APEXCOMMANDS", ACRX_CMD_MODAL, CommandsCommand);
    acedRegCmds->addCommand(Group, L"APEXDOCKSTATE", L"APEXDOCKSTATE", ACRX_CMD_MODAL, DockStateCommand);

    timer = [NSTimer timerWithTimeInterval:TickInterval repeats:YES block:^(NSTimer*) { Tick(); }];
    [NSRunLoop.mainRunLoop addTimer:timer forMode:NSRunLoopCommonModes];
    dispatch_async(dispatch_get_main_queue(), ^{ EnsureDock(); });   // once AutoCAD is idle
    Print(@"APEX loaded. Type APEX to show the APEX palette.");
}

void Stop() {
    LogInfo(@"plugin", @"APEX plugin stopping");
    [timer invalidate];
    timer = nil;
    [voice dispose];
    voice = nil;
    hud.Clear();
    [dock close];
    dock = nil;
    acDocManager->removeReactor(&documentEvents);
    acedEditor->removeReactor(&editorEvents);
    for (auto it = acDocManager->getDocumentIterator(); it && !it->done(); it->step()) Unhook(it->document());
    hooked.clear();
    acedRegCmds->removeGroup(Group);
    log::Forward = nullptr;
    log::CommandLine = nullptr;
    if (link) {
        link->Stop();
        delete link;
        link = nullptr;
    }
}

}  // namespace

extern "C" __attribute__((visibility("default"))) AcRx::AppRetCode acrxEntryPoint(AcRx::AppMsgCode msg, void* appId) {
    @autoreleasepool {
        @try {
            if (msg == AcRx::kInitAppMsg) {
                acrxDynamicLinker->unlockApplication(appId);
                acrxDynamicLinker->registerAppMDIAware(appId);
                Start();
            } else if (msg == AcRx::kUnloadAppMsg) {
                Stop();
            }
        } @catch (NSException* ex) {
            LogError(@"plugin", [@"APEX plugin failed: " stringByAppendingString:ex.reason ?: @""]);
        }
    }
    return AcRx::kRetOK;
}
