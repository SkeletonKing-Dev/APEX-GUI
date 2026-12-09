// Overlay built on AutoCAD facilities, as Hud.cs in the Windows plugin: the step's command is highlighted
// where a Mac user finds it (an amber outline on its Tool Sets button and a marker on its menu bar item;
// AutoCAD for Mac has no ribbon), and the area a step points at is circled in the drawing with transient
// graphics, at drawing coordinates. Nothing is added to the drawing. Main thread only.
#import "Apex.h"
#include <cmath>

// An amber outline drawn over a palette button; it never takes a click.
@interface ApexMarkView : NSView
@end

@implementation ApexMarkView
- (instancetype)initWithFrame:(NSRect)frame {
    if ((self = [super initWithFrame:frame])) {
        self.wantsLayer = YES;
        self.layer.borderColor = [NSColor colorWithSRGBRed:1.0 green:200 / 255.0 blue:0 alpha:1].CGColor;   // HUD tool amber
        self.layer.borderWidth = 2.5;
        self.layer.cornerRadius = 4;
    }
    return self;
}
- (NSView*)hitTest:(NSPoint)point { return nil; }
@end

namespace apex {

static const double MinMarkerFraction = 0.02;   // a region is at least this share of the drawing's (or view's) size

// What is highlighted now, and how to put it back.
static NSMutableArray<NSString*>* highlighted = [NSMutableArray array];
static NSMutableArray<NSView*>* marks = [NSMutableArray array];
static NSMutableArray<NSArray*>* menuItems = [NSMutableArray array];   // [item, title, attributed title or NSNull]
static NSString* const Marker = @"\u25B6 ";

static void ClearHighlight() {
    for (NSView* v in marks) [v removeFromSuperview];
    [marks removeAllObjects];
    for (NSArray* pair in menuItems) {
        NSMenuItem* item = pair[0];
        // Setting attributedTitle also sets title, so both are put back.
        item.attributedTitle = pair[2] == NSNull.null ? nil : pair[2];
        item.title = pair[1];
    }
    [menuItems removeAllObjects];
    [highlighted removeAllObjects];
}

static NSString* Unmarked(NSString* title) {
    return [title hasPrefix:Marker] ? [title substringFromIndex:Marker.length] : title;
}

static void MarkMenuItem(NSMenuItem* item) {
    NSString* title = Unmarked(item.title);
    [menuItems addObject:@[item, title, item.attributedTitle && ![item.title hasPrefix:Marker] ? item.attributedTitle : (id)NSNull.null]];
    NSFont* font = [NSFontManager.sharedFontManager convertFont:[NSFont menuFontOfSize:0] toHaveTrait:NSBoldFontMask];
    item.attributedTitle = [[NSAttributedString alloc]
        initWithString:[@"▶ " stringByAppendingString:item.title]
            attributes:@{NSFontAttributeName: font, NSForegroundColorAttributeName: NSColor.systemOrangeColor}];
}

static NSMenuItem* FindItem(NSMenu* menu, NSString* title) {
    for (NSMenuItem* item in menu.itemArray)
        if (!item.separatorItem && [CleanLabel(Unmarked(item.title)) caseInsensitiveCompare:title] == NSOrderedSame) return item;
    return nil;
}

// Menu items that still show the marker (none after Clear): what the menu bar really shows.
static void FindMarked(NSMenu* menu, NSString* path, NSMutableArray<NSString*>* found) {
    for (NSMenuItem* item in menu.itemArray) {
        NSString* here = path.length ? [NSString stringWithFormat:@"%@ > %@", path, Unmarked(item.title)] : item.title;
        if ([item.title hasPrefix:Marker]) [found addObject:[here stringByAppendingString:@" (menu marker)"]];
        if (item.submenu) FindMarked(item.submenu, here, found);
    }
}

// The menu bar item "Draw > Circle > Center, Radius" and the submenus leading to it.
static bool HighlightMenu(ApexButton* b) {
    if (!b) return false;
    NSMutableArray* path = [[b.group componentsSeparatedByString:@" > "] mutableCopy];
    [path addObject:b.item];
    NSMenu* menu = NSApp.mainMenu;
    NSMutableArray<NSMenuItem*>* found = [NSMutableArray array];
    for (NSString* title in path) {
        NSMenuItem* item = menu ? FindItem(menu, title) : nil;
        if (!item) return false;
        [found addObject:item];
        menu = item.submenu;
    }
    for (NSUInteger i = 1; i < found.count; ++i) MarkMenuItem(found[i]);   // menu bar titles cannot be styled
    [highlighted addObject:[NSString stringWithFormat:@"%@ > %@", b.place, b.item]];
    return true;
}

static NSString* ViewLabel(NSView* v) {
    NSString* text = v.toolTip.length ? v.toolTip : nil;
    if (!text.length) text = v.accessibilityLabel;
    if (!text.length && [v isKindOfClass:NSButton.class]) text = ((NSButton*)v).title;
    return CleanLabel(text ?: @"");
}

static NSView* FindView(NSView* root, NSSet<NSString*>* labels, NSView* skip) {
    if (!root || root == skip || root.hidden) return nil;
    NSString* label = ViewLabel(root);
    if (label.length && [labels containsObject:label.lowercaseString] && root.frame.size.width > 4
        && root.frame.size.width < 200 && root.superview) return root;
    for (NSView* child in root.subviews) {
        NSView* found = FindView(child, labels, skip);
        if (found) return found;
    }
    return nil;
}

// The command's button on the Tool Sets palette, found by its label or tooltip.
static bool HighlightToolSet(NSArray<ApexButton*>* buttons, ApexButton* b) {
    if (!b) return false;
    NSMutableSet* labels = [NSMutableSet setWithObject:b.label.lowercaseString];
    NSString* shown = ButtonLabel(buttons, b);
    if (shown.length) [labels addObject:shown.lowercaseString];
    for (NSWindow* window in NSApp.windows) {
        if (!window.visible || [window.title isEqualToString:@"APEX"]) continue;
        NSView* view = FindView(window.contentView, labels, nil);
        if (!view) continue;
        NSRect frame = NSInsetRect(view.frame, -2, -2);
        ApexMarkView* mark = [[ApexMarkView alloc] initWithFrame:frame];
        [view.superview addSubview:mark positioned:NSWindowAbove relativeTo:view];
        [marks addObject:mark];
        [highlighted addObject:[NSString stringWithFormat:@"%@ > %@", b.place, b.label]];
        return true;
    }
    return false;
}

// What is highlighted now; a menu marker left behind (a failed restore) is listed too.
NSArray<NSString*>* Hud::Highlighted() const {
    NSMutableArray<NSString*>* shown = [highlighted mutableCopy];
    if (!highlighted.count && NSApp.mainMenu) FindMarked(NSApp.mainMenu, @"", shown);
    return shown;
}

void Hud::Highlight(NSArray<ApexButton*>* buttons, NSString* tool) {
    ClearHighlight();
    HighlightToolSet(buttons, MainButton(buttons, tool, NO));
    HighlightMenu(MainButton(buttons, tool, YES));
}

static bool Point(id value, AcGePoint3d& p) {
    if (![value isKindOfClass:NSArray.class] || [value count] < 2) return false;
    double v[3] = {0, 0, 0};
    for (NSUInteger i = 0; i < MIN([value count], (NSUInteger)3); ++i) {
        id n = value[i];
        if (![n isKindOfClass:NSNumber.class] || !std::isfinite([n doubleValue])) return false;
        v[i] = [n doubleValue];
    }
    p = AcGePoint3d(v[0], v[1], v[2]);
    return true;
}

void Hud::Apply(NSDictionary* frame, NSArray<ApexButton*>* buttons, NSString* tool) {
    Clear();
    @try {
        if (tool) Highlight(buttons, tool);
    } @catch (NSException* ex) {
        LogWarn(@"hud", [NSString stringWithFormat:@"could not highlight %@: %@", tool, ex.reason]);
    }
    id steps = frame[@"steps"];
    if (![steps isKindOfClass:NSArray.class]) return;
    for (id s in steps) {
        if (![s isKindOfClass:NSDictionary.class]) continue;
        NSDictionary* p = [s[@"payload"] isKindOfClass:NSDictionary.class] ? s[@"payload"] : nil;
        NSString* kind = [s[@"kind"] isKindOfClass:NSString.class] ? s[@"kind"] : @"";
        if (!p) continue;
        NSString* text = [p[@"text"] isKindOfClass:NSString.class] ? p[@"text"] : @"";
        AcGePoint3d at;
        if ([kind isEqualToString:@"region"]) {
            // A region in another space (a FreeCAD sketch) is left out.
            NSString* space = [p[@"space"] isKindOfClass:NSString.class] ? p[@"space"] : @"world";
            if (![space isEqualToString:@"world"] || !Point(p[@"center"], at)) continue;
            double radius = [p[@"radius"] isKindOfClass:NSNumber.class] ? [p[@"radius"] doubleValue] : 0;
            AddRegion(at, std::isfinite(radius) ? radius : 0, text);
        } else if ([kind isEqualToString:@"arrow"] && Point(p[@"world"], at)) {
            AddRegion(at, 0, text);
        }
    }
}

// Highlights and markers removed (step changed, Clear, APEX gone).
void Hud::Clear() {
    ClearHighlight();
    AcGiTransientManager* tm = acgiGetTransientManager();
    AcArray<int> viewports;
    for (AcDbEntity* e : transients_) {
        if (tm) tm->eraseTransient(e, viewports);
        delete e;
    }
    transients_.clear();
}

// The size a marker is measured against: the drawing's extent, else the view's height.
static double Size(AcDbDatabase* db) {
    double size = 0;
    AcGePoint3d min = db->extmin(), max = db->extmax();
    if (min.x <= max.x && min.y <= max.y) size = std::max(max.x - min.x, max.y - min.y);
    if (!(size > 0) || size > 1e15) {
        resbuf rb = {};
        if (acedGetVar(L"VIEWSIZE", &rb) == RTNORM && rb.restype == RTREAL) size = rb.resval.rreal;
    }
    return size;
}

void Hud::AddRegion(const AcGePoint3d& center, double radius, NSString* text) {
    AcApDocument* doc = acDocManager->curDocument();
    if (!doc) return;
    AcDbDatabase* db = doc->database();
    radius = std::max(std::max(radius, Size(db) * MinMarkerFraction), 1e-6);
    Add(new AcDbCircle(center, AcGeVector3d::kZAxis, radius));
    Add(new AcDbCircle(center, AcGeVector3d::kZAxis, radius * 1.02));   // a bolder ring
    if (!text.length) return;
    AcDbText* label = new AcDbText();
    label->setDatabaseDefaults(db);
    label->setPosition(center + AcGeVector3d(radius * 0.8, radius * 0.8, 0));
    label->setHeight(radius * 0.4);
    label->setTextString(W(text).c_str());
    Add(label);
}

void Hud::Add(AcDbEntity* e) {
    AcApDocument* doc = acDocManager->curDocument();
    if (doc && !e->database()) e->setDatabaseDefaults(doc->database());
    AcCmColor color;
    color.setRGB(0x2f, 0x7f, 0xe0);   // the HUD's geometry blue (the QCAD plugin's GEOMETRY_COLOR)
    e->setColor(color);
    AcGiTransientManager* tm = acgiGetTransientManager();
    AcArray<int> viewports;
    if (tm && tm->addTransient(e, kAcGiDirectTopmost, 128, viewports)) transients_.push_back(e);
    else delete e;
}

}  // namespace apex
