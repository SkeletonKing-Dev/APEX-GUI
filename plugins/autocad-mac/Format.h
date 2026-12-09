// Helpers with no AutoCAD dependency, as Format.cs and ChatView.cs in plugins/autocad (tests/ runs them
// without AutoCAD). Foundation only.
#pragma once
#import <Foundation/Foundation.h>

namespace apex {

// ----- numbers and JSON, as the Windows plugin and the QCAD plugin write them -----
NSString* Num(double v);                 // 4 decimals at most: 80, 12.5, 0.3333
double Round(double v);
NSString* Pt(double x, double y);        // "(80, 0)"
double Deg(double radians);
long long NowNs();
NSString* Json(id value);                // one compact line; "" when value cannot be written

// ----- drawing settings -----
NSArray<NSString*>* OsnapModes(int osmode);
bool OsnapOn(int osmode);
NSString* Units(int insunits);

// ----- commands -----
NSString* CommandOfMacro(NSString* macro);   // "^C^C_circle _2p" -> "CIRCLE"
NSString* CleanLabel(NSString* text);        // one line, no "&" mnemonic, no trailing "..."
NSDictionary<NSString*, NSArray<NSString*>*>* ReadPgp(NSString* text);   // {COMMAND: [aliases]} from acad.pgp
NSString* Typed(NSString* command, NSDictionary<NSString*, NSArray<NSString*>*>* aliases);

// ----- the push-to-talk shortcut, Qt's portable text as the APEX app stores it ("Alt+Space") -----
// On macOS Qt's "Ctrl" is the Command key and "Meta" the Control key; "Alt" is Option.
enum { ShortcutCmd = 1, ShortcutOption = 2, ShortcutShift = 4, ShortcutControl = 8 };
struct Shortcut { int modifiers; int keyCode; };   // keyCode: macOS virtual key code, -1 when not a single chord
Shortcut ParseShortcut(NSString* text);
NSString* ShortcutText(NSString* text);           // how it is shown on a Mac: "Option+Space"

NSString* Escape(NSString* text);

// ----- the guide conversation, the same look as the FreeCAD, QCAD and Windows AutoCAD docks -----
extern NSString* const ChatEmpty;
NSString* ChatHtml(NSDictionary* state);           // state: the "chat" step's payload, or nil
NSString* ChatStatus(NSDictionary* state);
bool HasPlan(NSDictionary* state);
// The chat payload of a frame, the panel lines and the step's tool (nil when none).
void ReadFrame(NSDictionary* frame, NSDictionary** chat, NSArray<NSString*>** lines, NSString** tool);
NSString* StepText(NSArray<NSString*>* lines, NSString* where);
NSString* ChatPage(NSString* body);

}  // namespace apex

// ----- AutoCAD for Mac's own command layout (its Resources folder) -----
// AutoCAD for Mac has no ribbon. Its commands are on the Tool Sets palette (tool set > group, e.g.
// Drafting > Draw) and in the menu bar (Draw > Rectangle). Both are read from the application's CUI files:
// MenuGroup.cui (each action's label and command), ToolSetDefault.cui and PopMainMenu.cui.
@interface ApexButton : NSObject
@property(copy) NSString* command;    // global command name: RECTANG
@property(copy) NSString* label;      // "Rectangle"
@property(copy) NSString* macro;
@property(copy) NSString* toolSet;    // "Drafting" ("" for a menu item)
@property(copy) NSString* group;      // "Draw" (tool set group) or the menu path ("Draw")
@property(copy) NSString* dropDown;   // "Circle" for an item of the Circle drop-down, else ""
@property(copy) NSString* item;       // a menu item's own title ("Center, Radius"), else the label
@property(assign) BOOL menu;          // a menu bar item (else a Tool Sets button)
- (NSString*)place;                   // "Drafting > Draw", "Draw menu" or "Draw menu > Circle"
@end

namespace apex {

// Every Tool Sets button and menu bar item with a command, tool sets first. resources: the app's Resources.
NSArray<ApexButton*>* ReadCatalog(NSString* resources);
ApexButton* MainButton(NSArray<ApexButton*>* buttons, NSString* command, BOOL menu);
NSString* ButtonLabel(NSArray<ApexButton*>* buttons, ApexButton* main);
// {"op": "cad_commands", "version", "labels": {id: label}, "toolbar": {id: [label, place]}}
NSDictionary* CommandsMessage(NSArray<ApexButton*>* buttons, NSString* version);
// "Tool: Rectangle. Where: Tool Sets > Drafting > Draw, or Draw menu > Rectangle, or type REC"
NSString* Where(NSArray<ApexButton*>* buttons, NSString* command,
                NSDictionary<NSString*, NSArray<NSString*>*>* aliases);

}  // namespace apex
