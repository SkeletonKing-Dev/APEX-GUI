// Helpers with no AutoCAD dependency (see Format.h). Ported from Format.cs and ChatView.cs.
#import "Format.h"
#include <Carbon/Carbon.h>   // kVK_* virtual key codes only
#include <chrono>
#include <cmath>

namespace apex {

// ----- numbers and JSON -----

double Round(double v) {
    double r = std::round(v * 10000.0) / 10000.0;
    return r == 0 ? 0 : r;   // no "-0"
}

NSString* Num(double v) {
    if (!std::isfinite(v)) return @"0";
    NSString* s = [NSString stringWithFormat:@"%.4f", Round(v)];
    if ([s containsString:@"."]) {
        while ([s hasSuffix:@"0"]) s = [s substringToIndex:s.length - 1];
        if ([s hasSuffix:@"."]) s = [s substringToIndex:s.length - 1];
    }
    return [s isEqualToString:@"-0"] ? @"0" : s;
}

NSString* Pt(double x, double y) { return [NSString stringWithFormat:@"(%@, %@)", Num(x), Num(y)]; }

double Deg(double radians) { return Round(radians * 180.0 / M_PI); }

long long NowNs() {
    return std::chrono::duration_cast<std::chrono::nanoseconds>(
        std::chrono::system_clock::now().time_since_epoch()).count();
}

NSString* Json(id value) {
    if (!value || ![NSJSONSerialization isValidJSONObject:value]) return @"";
    NSData* data = [NSJSONSerialization dataWithJSONObject:value options:NSJSONWritingWithoutEscapingSlashes error:nil];
    return data ? [[NSString alloc] initWithData:data encoding:NSUTF8StringEncoding] : @"";
}

// ----- drawing settings -----

NSArray<NSString*>* OsnapModes(int osmode) {
    static const struct { int bit; const char* name; } snaps[] = {
        {1, "Endpoint"}, {2, "Midpoint"}, {4, "Center"}, {8, "Node"}, {16, "Quadrant"}, {32, "Intersection"},
        {64, "Insertion"}, {128, "Perpendicular"}, {256, "Tangent"}, {512, "Nearest"},
        {2048, "Apparent Intersection"}, {4096, "Extension"}, {8192, "Parallel"},
    };
    NSMutableArray* names = [NSMutableArray array];
    for (auto& s : snaps) if (osmode & s.bit) [names addObject:@(s.name)];
    return names;
}

bool OsnapOn(int osmode) { return (osmode & 16384) == 0 && (osmode & 0x3FFF) != 0; }

NSString* Units(int insunits) {
    switch (insunits) {
        case 1: return @"in";
        case 2: return @"ft";
        case 3: return @"mi";
        case 4: return @"mm";
        case 5: return @"cm";
        case 6: return @"m";
        case 7: return @"km";
        case 8: return @"microinches";
        case 9: return @"mils";
        case 10: return @"yd";
        case 14: return @"dm";
        default: return @"unitless";
    }
}

// ----- commands -----

static NSString* FirstGroup(NSString* pattern, NSString* text) {
    NSRegularExpression* re = [NSRegularExpression regularExpressionWithPattern:pattern options:0 error:nil];
    NSTextCheckingResult* m = [re firstMatchInString:text options:0 range:NSMakeRange(0, text.length)];
    return m && [m rangeAtIndex:1].location != NSNotFound ? [text substringWithRange:[m rangeAtIndex:1]] : nil;
}

NSString* CommandOfMacro(NSString* macro) {
    NSString* text = [[(macro ?: @"") stringByReplacingOccurrencesOfString:@"^C" withString:@""]
                      stringByReplacingOccurrencesOfString:@"^c" withString:@""];
    text = [text stringByTrimmingCharactersInSet:NSCharacterSet.whitespaceAndNewlineCharacterSet];
    NSString* command = FirstGroup(@"^[_.'\\s+\\-]*([A-Za-z][A-Za-z0-9_\\-]*)", text);
    return command ? command.uppercaseString : @"";
}

NSString* CleanLabel(NSString* text) {
    NSString* s = text ?: @"";
    s = [s stringByReplacingOccurrencesOfString:@"&&" withString:@"\x01"];
    s = [s stringByReplacingOccurrencesOfString:@"&" withString:@""];
    s = [s stringByReplacingOccurrencesOfString:@"\x01" withString:@"&"];
    NSRegularExpression* ws = [NSRegularExpression regularExpressionWithPattern:@"\\s+" options:0 error:nil];
    s = [ws stringByReplacingMatchesInString:s options:0 range:NSMakeRange(0, s.length) withTemplate:@" "];
    s = [s stringByTrimmingCharactersInSet:NSCharacterSet.whitespaceCharacterSet];
    while ([s hasSuffix:@"."] || [s hasSuffix:@"…"]) s = [s substringToIndex:s.length - 1];
    return [s stringByTrimmingCharactersInSet:NSCharacterSet.whitespaceCharacterSet];
}

NSDictionary<NSString*, NSArray<NSString*>*>* ReadPgp(NSString* text) {
    NSMutableDictionary<NSString*, NSMutableArray<NSString*>*>* aliases = [NSMutableDictionary dictionary];
    NSRegularExpression* re = [NSRegularExpression
        regularExpressionWithPattern:@"^([A-Za-z0-9_\\-]+)\\s*,\\s*\\*([A-Za-z0-9_\\-]+)$" options:0 error:nil];
    for (NSString* raw in [(text ?: @"") componentsSeparatedByString:@"\n"]) {
        NSString* line = [[raw componentsSeparatedByString:@";"].firstObject
                          stringByTrimmingCharactersInSet:NSCharacterSet.whitespaceAndNewlineCharacterSet];
        NSTextCheckingResult* m = [re firstMatchInString:line options:0 range:NSMakeRange(0, line.length)];
        if (!m) continue;
        NSString* command = [line substringWithRange:[m rangeAtIndex:2]].uppercaseString;
        NSString* alias = [line substringWithRange:[m rangeAtIndex:1]].uppercaseString;
        if (!aliases[command]) aliases[command] = [NSMutableArray array];
        [aliases[command] addObject:alias];
    }
    return aliases;
}

NSString* Typed(NSString* command, NSDictionary<NSString*, NSArray<NSString*>*>* aliases) {
    NSString* best = command;
    for (NSString* a in aliases[command.uppercaseString]) if (a.length < best.length) best = a;
    return best;
}

// ----- the push-to-talk shortcut -----

static int KeyCodeOf(NSString* name) {
    static NSDictionary<NSString*, NSNumber*>* keys = @{
        @"A": @(kVK_ANSI_A), @"B": @(kVK_ANSI_B), @"C": @(kVK_ANSI_C), @"D": @(kVK_ANSI_D), @"E": @(kVK_ANSI_E),
        @"F": @(kVK_ANSI_F), @"G": @(kVK_ANSI_G), @"H": @(kVK_ANSI_H), @"I": @(kVK_ANSI_I), @"J": @(kVK_ANSI_J),
        @"K": @(kVK_ANSI_K), @"L": @(kVK_ANSI_L), @"M": @(kVK_ANSI_M), @"N": @(kVK_ANSI_N), @"O": @(kVK_ANSI_O),
        @"P": @(kVK_ANSI_P), @"Q": @(kVK_ANSI_Q), @"R": @(kVK_ANSI_R), @"S": @(kVK_ANSI_S), @"T": @(kVK_ANSI_T),
        @"U": @(kVK_ANSI_U), @"V": @(kVK_ANSI_V), @"W": @(kVK_ANSI_W), @"X": @(kVK_ANSI_X), @"Y": @(kVK_ANSI_Y),
        @"Z": @(kVK_ANSI_Z), @"0": @(kVK_ANSI_0), @"1": @(kVK_ANSI_1), @"2": @(kVK_ANSI_2), @"3": @(kVK_ANSI_3),
        @"4": @(kVK_ANSI_4), @"5": @(kVK_ANSI_5), @"6": @(kVK_ANSI_6), @"7": @(kVK_ANSI_7), @"8": @(kVK_ANSI_8),
        @"9": @(kVK_ANSI_9),
        @"SPACE": @(kVK_Space), @"TAB": @(kVK_Tab), @"BACKSPACE": @(kVK_Delete), @"RETURN": @(kVK_Return),
        @"ENTER": @(kVK_Return), @"ESC": @(kVK_Escape), @"ESCAPE": @(kVK_Escape), @"DEL": @(kVK_ForwardDelete),
        @"DELETE": @(kVK_ForwardDelete), @"INS": @(kVK_Help), @"INSERT": @(kVK_Help), @"HOME": @(kVK_Home),
        @"END": @(kVK_End), @"PGUP": @(kVK_PageUp), @"PGDOWN": @(kVK_PageDown), @"LEFT": @(kVK_LeftArrow),
        @"UP": @(kVK_UpArrow), @"RIGHT": @(kVK_RightArrow), @"DOWN": @(kVK_DownArrow),
        @";": @(kVK_ANSI_Semicolon), @"=": @(kVK_ANSI_Equal), @",": @(kVK_ANSI_Comma), @"-": @(kVK_ANSI_Minus),
        @".": @(kVK_ANSI_Period), @"/": @(kVK_ANSI_Slash), @"`": @(kVK_ANSI_Grave), @"[": @(kVK_ANSI_LeftBracket),
        @"\\": @(kVK_ANSI_Backslash), @"]": @(kVK_ANSI_RightBracket), @"'": @(kVK_ANSI_Quote),
        @"F1": @(kVK_F1), @"F2": @(kVK_F2), @"F3": @(kVK_F3), @"F4": @(kVK_F4), @"F5": @(kVK_F5), @"F6": @(kVK_F6),
        @"F7": @(kVK_F7), @"F8": @(kVK_F8), @"F9": @(kVK_F9), @"F10": @(kVK_F10), @"F11": @(kVK_F11),
        @"F12": @(kVK_F12), @"F13": @(kVK_F13), @"F14": @(kVK_F14), @"F15": @(kVK_F15), @"F16": @(kVK_F16),
        @"F17": @(kVK_F17), @"F18": @(kVK_F18), @"F19": @(kVK_F19), @"F20": @(kVK_F20),
    };
    NSNumber* code = keys[name.uppercaseString];
    return code ? code.intValue : -1;
}

Shortcut ParseShortcut(NSString* text) {
    Shortcut none = {0, -1};
    NSString* trimmed = [text ?: @"" stringByTrimmingCharactersInSet:NSCharacterSet.whitespaceCharacterSet];
    if (trimmed.length == 0 || [trimmed containsString:@", "]) return none;   // a sequence of chords
    NSArray<NSString*>* parts = [trimmed componentsSeparatedByString:@"+"];
    // "Ctrl++" (the plus key) splits into an empty name: not supported, as on Windows
    int modifiers = 0;
    for (NSUInteger i = 0; i + 1 < parts.count; ++i) {
        NSString* m = [parts[i] stringByTrimmingCharactersInSet:NSCharacterSet.whitespaceCharacterSet].lowercaseString;
        if ([m isEqualToString:@"ctrl"]) modifiers |= ShortcutCmd;           // Qt on macOS: Ctrl = Command
        else if ([m isEqualToString:@"alt"]) modifiers |= ShortcutOption;
        else if ([m isEqualToString:@"shift"]) modifiers |= ShortcutShift;
        else if ([m isEqualToString:@"meta"]) modifiers |= ShortcutControl;  // Qt on macOS: Meta = Control
        else return none;
    }
    NSString* name = [parts.lastObject stringByTrimmingCharactersInSet:NSCharacterSet.whitespaceCharacterSet];
    int code = name.length ? KeyCodeOf(name) : -1;
    if (code < 0) return none;
    return {modifiers, code};
}

NSString* ShortcutText(NSString* text) {
    NSMutableArray* out = [NSMutableArray array];
    for (NSString* part in [text ?: @"" componentsSeparatedByString:@"+"]) {
        NSString* p = [part stringByTrimmingCharactersInSet:NSCharacterSet.whitespaceCharacterSet];
        NSString* low = p.lowercaseString;
        if ([low isEqualToString:@"ctrl"]) p = @"Cmd";
        else if ([low isEqualToString:@"alt"]) p = @"Option";
        else if ([low isEqualToString:@"meta"]) p = @"Control";
        [out addObject:p];
    }
    return [out componentsJoinedByString:@"+"];
}

NSString* Escape(NSString* text) {
    NSString* s = [(text ?: @"") stringByReplacingOccurrencesOfString:@"&" withString:@"&amp;"];
    s = [s stringByReplacingOccurrencesOfString:@"<" withString:@"&lt;"];
    return [s stringByReplacingOccurrencesOfString:@">" withString:@"&gt;"];
}

// ----- the guide conversation -----

NSString* const ChatEmpty =
    @"<i style='color:gray'>Ask for help with a drawing. The plan appears here and on the dashboard.</i>";

static NSDictionary* Dict(id v) { return [v isKindOfClass:NSDictionary.class] ? v : nil; }
static NSArray* Arr(id v) { return [v isKindOfClass:NSArray.class] ? v : nil; }
static NSString* Str(NSDictionary* d, NSString* key) {
    id v = Dict(d)[key];
    return [v isKindOfClass:NSString.class] ? v : @"";
}
static bool Int(NSDictionary* d, NSString* key, long* out) {
    id v = Dict(d)[key];
    if (![v isKindOfClass:NSNumber.class] || strcmp([v objCType], @encode(BOOL)) == 0) return false;
    double x = [v doubleValue];
    if (x != std::floor(x)) return false;
    *out = (long)x;
    return true;
}

static NSString* Steps(NSDictionary* turn, NSDictionary* active) {
    long liveTurn = 0, turnId = 0, index = 0, furthest = LONG_MAX;
    bool live = active && Int(active, @"turn", &liveTurn) && Int(turn, @"id", &turnId) && liveTurn == turnId;
    if (live) {
        Int(active, @"index", &index);
        if (!Int(active, @"furthest", &furthest)) furthest = LONG_MAX;
    }
    NSMutableString* sb = [NSMutableString stringWithString:@"<ol style='margin-top:2px;margin-bottom:2px'>"];
    long i = 0;
    for (id s in Arr(turn[@"steps"])) {
        NSString* text = Escape(Str(Dict(s), @"instruction"));
        if (live && i < index) text = [NSString stringWithFormat:@"<span style='color:gray'>&#10003; %@</span>", text];
        else if (live && i == index) text = [NSString stringWithFormat:@"<b>&#9654; %@</b>", text];
        if (live && i <= furthest)
            text = [NSString stringWithFormat:@"<a href='goto:%ld' style='text-decoration:none;color:inherit'>%@</a>", i, text];
        [sb appendFormat:@"<li>%@</li>", text];
        ++i;
    }
    [sb appendString:@"</ol>"];
    return sb;
}

NSString* ChatHtml(NSDictionary* state) {
    if (!Dict(state)) return ChatEmpty;
    static NSDictionary* origins = @{@"desktop": @"you", @"dashboard": @"dashboard", @"freecad": @"you",
                                     @"autocad": @"you", @"qcad": @"you"};
    NSMutableString* parts = [NSMutableString string];
    NSDictionary* active = Dict(state[@"active"]);
    for (id item in Arr(state[@"turns"])) {
        NSDictionary* t = Dict(item);
        if (!t) continue;
        NSString* role = Str(t, @"role"), *kind = Str(t, @"kind");
        if ([role isEqualToString:@"user"]) {
            NSString* origin = Str(t, @"origin");
            NSString* who = origins[origin] ?: origin;
            [parts appendFormat:@"<p style='margin:6px 0 2px 0'><span style='color:gray'>%@:</span> <b>%@</b></p>",
                                Escape(who), Escape(Str(t, @"text"))];
        } else if ([kind isEqualToString:@"error"]) {
            [parts appendFormat:@"<p style='margin:2px 0;color:#c62828'>Error: %@</p>", Escape(Str(t, @"text"))];
        } else if ([kind isEqualToString:@"note"]) {
            [parts appendFormat:@"<p style='margin:2px 0;color:gray'><i>%@</i></p>", Escape(Str(t, @"text"))];
        } else {
            NSString* title = Str(t, @"title");
            [parts appendFormat:@"<p style='margin:2px 0 0 0'><u>%@</u></p>%@",
                                Escape(title.length ? title : @"Plan"), Steps(t, active)];
            NSArray* sources = Arr(t[@"sources"]);
            if (sources.count) {
                NSMutableArray* titles = [NSMutableArray array];
                for (id s in sources) [titles addObject:Escape(Str(Dict(s), @"title"))];
                [parts appendFormat:@"<p style='margin:0;color:gray;font-size:small'>Sources: %@</p>",
                                    [titles componentsJoinedByString:@" &middot; "]];
            }
        }
    }
    if ([Str(Dict(state[@"status"]), @"state") isEqualToString:@"thinking"])
        [parts appendString:@"<p style='color:gray'><i>Thinking...</i></p>"];
    return parts.length ? parts : ChatEmpty;
}

NSString* ChatStatus(NSDictionary* state) {
    if (!Dict(state)) return @"";
    NSString* text = Str(Dict(state[@"status"]), @"text");
    if (text.length) return text;
    NSString* backend = Str(state, @"backend");
    return backend.length ? [@"Model: " stringByAppendingString:backend] : @"";
}

bool HasPlan(NSDictionary* state) { return Dict(Dict(state)[@"active"]) != nil; }

void ReadFrame(NSDictionary* frame, NSDictionary** chat, NSArray<NSString*>** lines, NSString** tool) {
    NSDictionary* foundChat = nil;
    NSMutableArray<NSString*>* found = [NSMutableArray array];
    NSString* foundTool = nil;
    for (id item in Arr(Dict(frame)[@"steps"])) {
        NSDictionary* s = Dict(item);
        NSDictionary* p = Dict(s[@"payload"]);
        if (!p) continue;
        NSString* kind = Str(s, @"kind");
        if ([kind isEqualToString:@"chat"]) foundChat = p;
        else if ([kind isEqualToString:@"panel"]) {
            for (id l in Arr(p[@"lines"]))
                [found addObject:[l isKindOfClass:NSString.class] ? l : [NSString stringWithFormat:@"%@", l]];
        } else if ([kind isEqualToString:@"highlight"] && Str(p, @"tool").length) foundTool = Str(p, @"tool");
    }
    if (chat) *chat = foundChat;
    if (lines) *lines = found;
    if (tool) *tool = foundTool;
}

NSString* StepText(NSArray<NSString*>* lines, NSString* where) {
    if (lines.count == 0) return @"";
    NSString* text = lines[0];
    if (lines.count > 1)
        text = [NSString stringWithFormat:@"%@\n%@", text,
                [[lines subarrayWithRange:NSMakeRange(1, lines.count - 1)] componentsJoinedByString:@" "]];
    return where.length ? [NSString stringWithFormat:@"%@\n%@", text, where] : text;
}

NSString* ChatPage(NSString* body) {
    return [NSString stringWithFormat:
        @"<!DOCTYPE html><html><head><meta charset='utf-8'>"
        @"<style>body{font-family:-apple-system,'Helvetica Neue',sans-serif;font-size:12px;margin:6px;"
        @"background:#ffffff;color:#1d2a30}ol{padding-left:20px}a{cursor:pointer}</style></head><body>%@"
        @"<a id='end'></a></body></html>", body ?: @""];
}

}  // namespace apex

// ----- AutoCAD for Mac's command layout -----

@implementation ApexButton
- (NSString*)place {
    if (self.menu) {
        NSMutableArray* parts = [[self.group componentsSeparatedByString:@" > "] mutableCopy];
        parts[0] = [parts[0] stringByAppendingString:@" menu"];
        return [parts componentsJoinedByString:@" > "];
    }
    return self.group.length ? [NSString stringWithFormat:@"%@ > %@", self.toolSet, self.group] : self.toolSet;
}
@end

namespace apex {

// "$(if,$(eq,$(getvar,blockeditor),1),~)&Viewports" -> "Viewports": the DIESEL part only greys a menu out.
static NSString* MenuName(NSString* name) {
    NSString* s = name ?: @"";
    while ([s hasPrefix:@"$("]) {
        int depth = 0;
        NSUInteger end = NSNotFound;
        for (NSUInteger i = 0; i < s.length; ++i) {
            unichar c = [s characterAtIndex:i];
            if (c == '(') ++depth;
            else if (c == ')' && --depth == 0) { end = i; break; }
        }
        if (end == NSNotFound) break;
        s = [s substringFromIndex:end + 1];
    }
    while ([s hasPrefix:@"~"]) s = [s substringFromIndex:1];
    return CleanLabel(s);
}

// The palette's names for the tool sets in ToolSetDefault.cui.
static NSString* ToolSetName(NSString* uid) {
    static NSDictionary* names = @{@"2DDrafting": @"Drafting", @"3DModeling": @"Modeling"};
    return names[uid] ?: uid;
}

static NSString* Attr(NSXMLElement* e, NSString* name) { return [e attributeForName:name].stringValue ?: @""; }

static NSXMLDocument* ReadXml(NSString* path) {
    NSData* data = [NSData dataWithContentsOfFile:path];
    return data ? [[NSXMLDocument alloc] initWithData:data options:0 error:nil] : nil;
}



static void WalkToolSet(NSXMLElement* node, NSString* toolSet, NSString* group, NSString* dropDown,
                        NSDictionary* actions, NSMutableArray* out) {
    for (NSXMLNode* child in node.children) {
        if (child.kind != NSXMLElementKind) continue;
        NSXMLElement* e = (NSXMLElement*)child;
        if ([e.name isEqualToString:@"Collection"]) {
            WalkToolSet(e, toolSet, group, dropDown, actions, out);
        } else if ([e.name isEqualToString:@"Control"]) {
            NSString* name = Attr(e, @"Name");
            NSString* inner = dropDown;
            if ([Attr(e, @"Type") isEqualToString:@"SplitButton"] && name.length)
                inner = CleanLabel([name stringByReplacingOccurrencesOfString:@" Drop-down" withString:@""]);
            WalkToolSet(e, toolSet, group, inner, actions, out);
        } else if ([e.name isEqualToString:@"Action"]) {
            NSDictionary* a = actions[Attr(e, @"ActionID")];
            if (!a || ![a[@"command"] length]) continue;
            ApexButton* b = [ApexButton new];
            b.command = a[@"command"]; b.label = a[@"label"]; b.macro = a[@"macro"];
            b.toolSet = toolSet; b.group = group; b.dropDown = dropDown ?: @""; b.item = b.label; b.menu = NO;
            [out addObject:b];
        }
    }
}

static void WalkMenu(NSXMLElement* node, NSArray<NSString*>* path, NSDictionary* actions, NSMutableArray* out) {
    for (NSXMLNode* child in node.children) {
        if (child.kind != NSXMLElementKind) continue;
        NSXMLElement* e = (NSXMLElement*)child;
        if ([e.name isEqualToString:@"Collection"]) {
            NSString* name = MenuName(Attr(e, @"Name"));
            WalkMenu(e, name.length ? [path arrayByAddingObject:name] : path, actions, out);
        } else if ([e.name isEqualToString:@"Control"] && path.count) {
            NSXMLElement* action = [e elementsForName:@"Action"].firstObject;
            NSDictionary* a = action ? actions[Attr(action, @"ActionID")] : nil;
            if (!a || ![a[@"command"] length]) continue;
            NSString* item = MenuName(Attr(e, @"Name"));
            ApexButton* b = [ApexButton new];
            b.command = a[@"command"]; b.label = [a[@"label"] length] ? a[@"label"] : item; b.macro = a[@"macro"];
            b.item = item.length ? item : b.label;
            b.toolSet = @""; b.group = [path componentsJoinedByString:@" > "]; b.dropDown = @""; b.menu = YES;
            [out addObject:b];
        }
    }
}

NSArray<ApexButton*>* ReadCatalog(NSString* resources) {
    NSMutableDictionary* actions = [NSMutableDictionary dictionary];
    NSXMLDocument* defs = ReadXml([resources stringByAppendingPathComponent:@"MenuGroup.cui"]);
    for (NSXMLElement* e in [defs nodesForXPath:@"//ActionDef" error:nil]) {
        NSString* macro = Attr(e, @"Command");
        NSString* command = Attr(e, @"CLICommand").uppercaseString;
        if (!command.length) command = CommandOfMacro(macro);
        NSString* uid = Attr(e, @"UID");
        if (!uid.length) continue;
        actions[uid] = @{@"label": CleanLabel(Attr(e, @"Name")), @"macro": macro, @"command": command};
    }
    NSMutableArray* out = [NSMutableArray array];
    NSXMLDocument* tools = ReadXml([resources stringByAppendingPathComponent:@"ToolSetDefault.cui"]);
    // <Root><Collection><Collection UID="2DDrafting"><Collection Name="Draw"> ... <Action ActionID=.../>
    for (NSXMLElement* set in [tools nodesForXPath:@"/Root/Collection/Collection" error:nil]) {
        NSString* toolSet = ToolSetName(Attr(set, @"UID").length ? Attr(set, @"UID") : Attr(set, @"Name"));
        for (NSXMLElement* group in [set elementsForName:@"Collection"])
            WalkToolSet(group, toolSet, CleanLabel(Attr(group, @"Name")), @"", actions, out);
    }
    NSXMLDocument* menus = ReadXml([resources stringByAppendingPathComponent:@"PopMainMenu.cui"]);
    if (menus.rootElement) WalkMenu(menus.rootElement, @[], actions, out);
    return out;
}

static bool Bare(ApexButton* b, NSString* command) {
    NSString* rest = [[b.macro stringByReplacingOccurrencesOfString:@"^C" withString:@""]
                      stringByReplacingOccurrencesOfString:@"^c" withString:@""];
    rest = [rest stringByTrimmingCharactersInSet:[NSCharacterSet characterSetWithCharactersInString:@" _.'-"]];
    return [rest caseInsensitiveCompare:command] == NSOrderedSame;
}

ApexButton* MainButton(NSArray<ApexButton*>* buttons, NSString* command, BOOL menu) {
    ApexButton* first = nil;
    for (ApexButton* b in buttons) {
        if (b.menu != menu || ![b.command isEqualToString:command]) continue;
        if (!first) first = b;
        if (Bare(b, command)) return b;
    }
    return first;
}

NSString* ButtonLabel(NSArray<ApexButton*>* buttons, ApexButton* main) {
    if (!main.dropDown.length) return main.label;
    for (ApexButton* b in buttons)
        if (!b.menu && [b.dropDown isEqualToString:main.dropDown] && [b.group isEqualToString:main.group]
            && [b.toolSet isEqualToString:main.toolSet] && ![b.command isEqualToString:main.command])
            return main.label;
    return main.dropDown;
}

NSDictionary* CommandsMessage(NSArray<ApexButton*>* buttons, NSString* version) {
    NSMutableDictionary* labels = [NSMutableDictionary dictionary];
    NSMutableDictionary* toolbar = [NSMutableDictionary dictionary];
    for (ApexButton* b in buttons) {
        if (labels[b.command]) continue;
        ApexButton* main = MainButton(buttons, b.command, NO) ?: MainButton(buttons, b.command, YES);
        NSString* label = main.menu ? main.label : ButtonLabel(buttons, main);
        labels[b.command] = label;
        toolbar[b.command] = @[label, main.place];
    }
    return @{@"op": @"cad_commands", @"version": version ?: @"", @"labels": labels, @"toolbar": toolbar};
}

NSString* Where(NSArray<ApexButton*>* buttons, NSString* command,
                NSDictionary<NSString*, NSArray<NSString*>*>* aliases) {
    ApexButton* tool = MainButton(buttons, command, NO);
    ApexButton* menu = MainButton(buttons, command, YES);
    NSString* typed = Typed(command, aliases);
    if (!tool && !menu) return [NSString stringWithFormat:@"Tool: %@. Type %@", command, typed];
    NSString* label = tool ? ButtonLabel(buttons, tool) : menu.label;
    NSMutableArray* places = [NSMutableArray array];
    if (tool) {
        NSString* place = [@"Tool Sets > " stringByAppendingString:tool.place];
        if (tool.dropDown.length && ![tool.dropDown isEqualToString:label])
            place = [place stringByAppendingFormat:@" (%@ drop-down)", tool.dropDown];
        else if (tool.dropDown.length && ![tool.label isEqualToString:label]) {
            NSString* variant = tool.label;   // "Circle, Center, Radius" in the Circle drop-down: "Center, Radius"
            NSString* prefix = [label stringByAppendingString:@", "];
            if ([variant hasPrefix:prefix]) variant = [variant substringFromIndex:prefix.length];
            place = [place stringByAppendingFormat:@" (%@ drop-down > %@)", label, variant];
        }
        [places addObject:place];
    }
    if (menu) [places addObject:[NSString stringWithFormat:@"%@ > %@", menu.place, menu.item]];
    return [NSString stringWithFormat:@"Tool: %@. Where: %@, or type %@", label,
            [places componentsJoinedByString:@", or "], typed];
}

}  // namespace apex
