// The AutoCAD for Mac plugin for APEX: shared declarations (ObjectARX + Cocoa). See Plugin.mm.
#pragma once
#import <Cocoa/Cocoa.h>
#include <string>
#include <vector>
#include "WinStubs.h"
#include "adesk.h"
#include "rxregsvc.h"
#include "aced.h"
#include "accmd.h"
#include "adslib.h"
#include "acedads.h"
#include "acdocman.h"
#include "dbmain.h"
#include "dbents.h"
#include "dbsymtb.h"
#include "dbapserv.h"
#include "acgitransient.h"
#import "Format.h"
#import "Link.h"

namespace apex {

NSString* Str(const ACHAR* s);              // ACHAR (UTF-32 wchar_t on macOS) -> NSString
std::wstring W(NSString* s);                // NSString -> ACHAR text
NSString* HandleOf(const AcDbObject* o);    // "2A"
void Print(NSString* text);                 // a line on AutoCAD's command line (main thread)

// ----- the open drawings for the guide (State.mm), the shape the Windows plugin sends -----
//   {"application", "active_document", "command", "space", "selection", "modes",
//    "documents": [{"name", "label", "file", "units", "current_layer", "layers", "extent", "truncated",
//                   "objects": [{"name": handle, "label", "type", "layer", "props"}]}]}
NSString* TypeName(const AcDbObject* o);    // the guide's entity type: line, circle, polyline...
NSString* DrawingName(AcApDocument* d);     // "Drawing1.dwg"
NSString* Product();                        // "AutoCAD 2027 for Mac"
NSDictionary* ReadState();                  // nil while a drawing is busy (a command holds it): try again later
NSString* Look();                           // fingerprint of the drawings, command, selection and modes
int IntVar(const ACHAR* name);
NSString* StrVar(const ACHAR* name);

// ----- the overlay (Hud.mm): the step's command highlighted on the Tool Sets palette and in the menu bar,
// the area a step points at circled in the drawing with transient graphics -----
class Hud {
public:
    void Apply(NSDictionary* frame, NSArray<ApexButton*>* buttons, NSString* tool);
    void Clear();
    int Markers() const { return (int)transients_.size(); }
    NSArray<NSString*>* Highlighted() const;
private:
    void Highlight(NSArray<ApexButton*>* buttons, NSString* tool);
    void AddRegion(const AcGePoint3d& center, double radius, NSString* text);
    void Add(AcDbEntity* entity);
    std::vector<AcDbEntity*> transients_;
};

}  // namespace apex

// ----- the APEX palette (Dock.mm): status, the conversation, the current step, Back / Next / Stop / Clear
// and the ask box, as the Windows palette and the FreeCAD and QCAD docks. Main thread only. -----
typedef void (^ApexGuide)(NSString* action, NSDictionary* extra);

@interface ApexDock : NSObject
- (instancetype)initWithGuide:(ApexGuide)guide host:(NSString*)host port:(int)port;
- (void)show;
- (void)close;
- (BOOL)connected;
- (void)setConnected:(BOOL)connected;
- (void)setStatus:(NSString*)text;
- (void)askText:(NSString*)text;            // APEXASK: as typing in the ask box
- (BOOL)press:(NSString*)name;              // APEXGUIDE: Back / Next / Stop / Clear
- (void)applyChat:(NSDictionary*)chat lines:(NSArray<NSString*>*)lines where:(NSString*)where;
- (void)addToAskRow:(NSView*)view;
- (NSMutableDictionary*)describe;           // for APEXDOCKSTATE
@property(copy) void (^controlsChanged)(void);
@end

// ----- push-to-talk (Voice.mm) -----
@interface ApexVoice : NSObject
- (instancetype)initWithDock:(ApexDock*)dock send:(void (^)(NSString* base64))send;
- (BOOL)start;
- (void)stop:(BOOL)send;
- (void)cancel;
- (void)tick;
- (void)dispose;
- (BOOL)recording;
- (NSDictionary*)describe;
+ (NSString*)findRecorder;
@end
