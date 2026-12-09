// The open drawings for the guide, in the shape the Windows plugin (CadState.cs) and the QCAD plugin send
// (src/apex/guide/context.py). Main thread only; every object is read on its own, so one that cannot be
// read is left out.
#import "Apex.h"
#include "acutmem.h"
#include "dbelipse.h"
#include "dbspline.h"
#include "dbpl.h"
#include "dbhatch.h"
#include "dbdim.h"
#include "dbmtext.h"
#include "dbtable.h"
#include "dbmleader.h"
#include "dblead.h"
#include "dbregion.h"
#include "dbxline.h"
#include "dbray.h"
#include "dbdynblk.h"
#include <cmath>

namespace apex {

static const int MaxObjects = 150;       // objects per drawing sent with their geometry; the rest are counted
static const int MaxExtentScan = 5000;   // objects measured for the drawing's extent
static const int MaxSelection = 20;
static const int MaxPolylinePoints = 8;  // a polyline with at most this many vertices lists them

NSString* Str(const ACHAR* s) {
    if (!s) return @"";
    return [[NSString alloc] initWithBytes:s length:wcslen(s) * sizeof(ACHAR)
                                  encoding:NSUTF32LittleEndianStringEncoding] ?: @"";
}

std::wstring W(NSString* s) {
    NSData* data = [s ?: @"" dataUsingEncoding:NSUTF32LittleEndianStringEncoding];
    return std::wstring((const wchar_t*)data.bytes, data.length / sizeof(wchar_t));
}

static NSString* HandleText(const AcDbHandle& h) {
    ACHAR buffer[32] = {};
    h.getIntoAsciiBuffer(buffer, 32);
    return Str(buffer).uppercaseString;
}

NSString* HandleOf(const AcDbObject* o) {
    AcDbHandle h;
    o->getAcDbHandle(h);
    return HandleText(h);
}

void Print(NSString* text) { acutPrintf(L"\n%ls\n", W(text).c_str()); }

int IntVar(const ACHAR* name) {
    resbuf rb = {};
    if (acedGetVar(name, &rb) != RTNORM) return 0;
    switch (rb.restype) {
        case RTSHORT: return rb.resval.rint;
        case RTLONG: return (int)rb.resval.rlong;
        case RTREAL: return (int)rb.resval.rreal;
        case RTSTR: acutDelString(rb.resval.rstring); return 0;
        default: return 0;
    }
}

NSString* StrVar(const ACHAR* name) {
    resbuf rb = {};
    if (acedGetVar(name, &rb) != RTNORM || rb.restype != RTSTR) return @"";
    NSString* value = Str(rb.resval.rstring);
    acutDelString(rb.resval.rstring);
    return value;
}

NSString* TypeName(const AcDbObject* o) {
    if (AcDbLine::cast(o)) return @"line";
    if (AcDbCircle::cast(o)) return @"circle";
    if (AcDbArc::cast(o)) return @"arc";
    if (AcDbPolyline::cast(o) || AcDb2dPolyline::cast(o) || AcDb3dPolyline::cast(o)) return @"polyline";
    if (AcDbEllipse::cast(o)) return @"ellipse";
    if (AcDbPoint::cast(o)) return @"point";
    if (AcDbDimension::cast(o)) return @"dimension";
    if (AcDbHatch::cast(o)) return @"hatch";
    if (AcDbText::cast(o) || AcDbMText::cast(o)) return @"text";
    if (AcDbSpline::cast(o)) return @"spline";
    if (AcDbTable::cast(o)) return @"table";            // a table is also a block reference
    if (AcDbBlockReference::cast(o)) return @"block";
    if (AcDbMLeader::cast(o) || AcDbLeader::cast(o)) return @"leader";
    if (AcDbXline::cast(o)) return @"xline";
    if (AcDbRay::cast(o)) return @"ray";
    NSString* name = Str(o->isA()->name());   // AcDbRegion -> region, AcDbSolid -> solid...
    if ([name hasPrefix:@"AcDb"]) name = [name substringFromIndex:4];
    return name.lowercaseString;
}

static NSString* Label(NSString* type, NSString* handle) {
    static NSDictionary* labels = @{
        @"line": @"Line", @"circle": @"Circle", @"arc": @"Arc", @"polyline": @"Polyline", @"ellipse": @"Ellipse",
        @"point": @"Point", @"dimension": @"Dimension", @"hatch": @"Hatch", @"text": @"Text", @"spline": @"Spline",
        @"block": @"Block", @"leader": @"Leader", @"xline": @"Construction Line", @"ray": @"Ray",
        @"region": @"Region", @"table": @"Table",
    };
    return [NSString stringWithFormat:@"%@ %@", labels[type] ?: @"Object", handle];
}

static NSString* Trim(NSString* text) {
    NSString* t = [[text ?: @"" stringByReplacingOccurrencesOfString:@"\r" withString:@" "]
                   stringByReplacingOccurrencesOfString:@"\n" withString:@" "];
    return t.length > 60 ? [t substringToIndex:60] : t;
}

static NSString* RecordName(AcDbObjectId id) {
    AcDbSymbolTableRecord* record = nullptr;
    if (acdbOpenObject(record, id, AcDb::kForRead) != Acad::eOk) return @"";
    AcString name;
    record->getName(name);
    record->close();
    return Str(name.kwszPtr());
}

// Geometry as short text, for the prompt and the change history.
static NSDictionary* Props(AcDbEntity* e) {
    NSMutableDictionary* p = [NSMutableDictionary dictionary];
    if (auto l = AcDbLine::cast(e)) {
        AcGePoint3d a = l->startPoint(), b = l->endPoint();
        double angle = std::atan2(b.y - a.y, b.x - a.x);
        if (angle < 0) angle += 2 * M_PI;
        p[@"from"] = Pt(a.x, a.y);
        p[@"to"] = Pt(b.x, b.y);
        p[@"length"] = @(Round(a.distanceTo(b)));
        p[@"angle"] = @(Deg(angle));
    } else if (auto c = AcDbCircle::cast(e)) {
        p[@"center"] = Pt(c->center().x, c->center().y);
        p[@"radius"] = @(Round(c->radius()));
    } else if (auto a = AcDbArc::cast(e)) {
        p[@"center"] = Pt(a->center().x, a->center().y);
        p[@"radius"] = @(Round(a->radius()));
        p[@"start angle"] = @(Deg(a->startAngle()));
        p[@"end angle"] = @(Deg(a->endAngle()));
    } else if (auto pl = AcDbPolyline::cast(e)) {
        unsigned int n = pl->numVerts();
        p[@"vertices"] = @(n);
        p[@"closed"] = @((bool)pl->isClosed());
        double end = 0, length = 0;
        if (pl->getEndParam(end) == Acad::eOk && pl->getDistAtParam(end, length) == Acad::eOk)
            p[@"length"] = @(Round(length));
        if (n <= (unsigned)MaxPolylinePoints) {
            NSMutableArray* pts = [NSMutableArray array];
            for (unsigned int i = 0; i < n; ++i) {
                AcGePoint2d v;
                if (pl->getPointAt(i, v) == Acad::eOk) [pts addObject:Pt(v.x, v.y)];
            }
            p[@"points"] = [pts componentsJoinedByString:@" "];
        }
    } else if (auto el = AcDbEllipse::cast(e)) {
        p[@"center"] = Pt(el->center().x, el->center().y);
        p[@"major radius"] = @(Round(el->majorAxis().length()));
        p[@"ratio"] = @(Round(el->radiusRatio()));
    } else if (auto pt = AcDbPoint::cast(e)) {
        p[@"position"] = Pt(pt->position().x, pt->position().y);
    } else if (auto d = AcDbDimension::cast(e)) {
        double value = 0;
        if (d->measurement(value) == Acad::eOk) p[@"value"] = @(Round(value));
    } else if (auto t = AcDbText::cast(e)) {
        AcString s;
        t->textString(s);
        p[@"text"] = Trim(Str(s.kwszPtr()));
        p[@"position"] = Pt(t->position().x, t->position().y);
    } else if (auto mt = AcDbMText::cast(e)) {
        AcString s;
        mt->text(s);
        p[@"text"] = Trim(Str(s.kwszPtr()));
        p[@"position"] = Pt(mt->location().x, mt->location().y);
    } else if (auto h = AcDbHatch::cast(e)) {
        p[@"pattern"] = Str(h->patternName());
    } else if (auto br = AcDbBlockReference::cast(e)) {
        if (!AcDbTable::cast(e)) {
            AcDbObjectId block = br->blockTableRecord();
            AcDbDynBlockReference dyn(br->objectId());
            if (dyn.isDynamicBlock()) block = dyn.dynamicBlockTableRecord();
            p[@"block"] = RecordName(block);
            p[@"position"] = Pt(br->position().x, br->position().y);
        }
    }
    return p;
}

NSString* DrawingName(AcApDocument* d) {
    return d ? Str(d->fileName()).lastPathComponent : @"";
}

NSString* Product() {
    NSString* name = [NSBundle.mainBundle objectForInfoDictionaryKey:@"CFBundleName"];
    if (![name isKindOfClass:NSString.class] || !name.length) name = @"AutoCAD";
    return [name stringByAppendingString:@" for Mac"];
}

static NSDictionary* Drawing(AcApDocument* doc) {
    AcDbDatabase* db = doc->database();
    NSString* name = DrawingName(doc);
    NSMutableArray* objects = [NSMutableArray array];
    NSMutableArray* layers = [NSMutableArray array];
    NSString* current = RecordName(db->clayer());
    int total = 0;
    double minX = INFINITY, minY = INFINITY, maxX = -INFINITY, maxY = -INFINITY;

    AcDbLayerTable* lt = nullptr;
    if (db->getLayerTable(lt, AcDb::kForRead) == Acad::eOk) {
        AcDbLayerTableIterator* it = nullptr;
        if (lt->newIterator(it) == Acad::eOk) {
            for (; !it->done(); it->step()) {
                AcDbObjectId id;
                if (it->getRecordId(id) == Acad::eOk) {
                    NSString* layer = RecordName(id);
                    if (layer.length) [layers addObject:layer];
                }
            }
            delete it;
        }
        lt->close();
    }

    AcDbBlockTable* bt = nullptr;
    AcDbBlockTableRecord* model = nullptr;
    if (db->getBlockTable(bt, AcDb::kForRead) == Acad::eOk) {
        bt->getAt(ACDB_MODEL_SPACE, model, AcDb::kForRead);
        bt->close();
    }
    if (model) {
        AcDbBlockTableRecordIterator* it = nullptr;
        if (model->newIterator(it) == Acad::eOk) {
            for (; !it->done(); it->step()) {
                ++total;
                if ((int)objects.count >= MaxObjects && total > MaxExtentScan) continue;
                AcDbEntity* e = nullptr;
                if (it->getEntity(e, AcDb::kForRead) != Acad::eOk || !e) continue;
                if (total <= MaxExtentScan && !AcDbXline::cast(e) && !AcDbRay::cast(e)) {
                    AcDbExtents box;
                    if (e->getGeomExtents(box) == Acad::eOk) {
                        minX = std::min(minX, box.minPoint().x); minY = std::min(minY, box.minPoint().y);
                        maxX = std::max(maxX, box.maxPoint().x); maxY = std::max(maxY, box.maxPoint().y);
                    }
                }
                if ((int)objects.count < MaxObjects) {
                    NSString* type = TypeName(e);
                    NSString* handle = HandleOf(e);
                    AcString layer;
                    e->layer(layer);
                    [objects addObject:@{@"name": handle, @"label": Label(type, handle), @"type": type,
                                         @"layer": Str(layer.kwszPtr()), @"props": Props(e)}];
                }
                e->close();
            }
            delete it;
        }
        model->close();
    }
    [layers sortUsingSelector:@selector(caseInsensitiveCompare:)];
    NSString* path = Str(doc->fileName());
    NSMutableDictionary* d = [@{
        @"name": name, @"label": name, @"file": [path containsString:@"/"] ? path : @"",
        @"units": Units((int)db->insunits()), @"current_layer": current, @"layers": layers,
        @"objects": objects, @"truncated": @(MAX(0, total - (int)objects.count)),
    } mutableCopy];
    if (minX <= maxX) d[@"extent"] = [NSString stringWithFormat:@"%@ to %@", Pt(minX, minY), Pt(maxX, maxY)];
    return d;
}

static NSDictionary* Modes() {
    int osmode = IntVar(L"OSMODE");
    return @{
        @"osnap": @(OsnapOn(osmode)), @"osnap_modes": OsnapModes(osmode),
        @"ortho": @(IntVar(L"ORTHOMODE") != 0), @"polar": @((IntVar(L"AUTOSNAP") & 8) != 0),
        @"dynamic_input": @(IntVar(L"DYNMODE") > 0), @"grid": @(IntVar(L"GRIDMODE") != 0),
        @"snap": @(IntVar(L"SNAPMODE") != 0),
    };
}

static NSString* Space() {
    if (IntVar(L"TILEMODE") == 1) return @"Model";
    NSString* tab = StrVar(L"CTAB");
    return tab.length ? tab : @"Layout";
}

static NSString* RunningCommand() {
    // CMDNAMES: "LINE", or "LINE'ZOOM" when a transparent command runs inside another
    NSString* names = StrVar(L"CMDNAMES");
    NSString* last = @"";
    for (NSString* part in [names componentsSeparatedByString:@"'"]) if (part.length) last = part;
    return [last stringByTrimmingCharactersInSet:[NSCharacterSet characterSetWithCharactersInString:@"_."]].uppercaseString;
}

static AcDbObjectIdArray Selected() {
    AcDbObjectIdArray ids;
    if (acedGetCurrentSelectionSet(ids) != Acad::eOk) ids.setLogicalLength(0);
    return ids;
}

static NSArray* SelectionLabels() {
    NSMutableArray* labels = [NSMutableArray array];
    AcDbObjectIdArray ids = Selected();
    for (int i = 0; i < ids.length() && (int)labels.count < MaxSelection; ++i) {
        AcDbObject* o = nullptr;
        if (acdbOpenObject(o, ids[i], AcDb::kForRead) != Acad::eOk) continue;
        [labels addObject:Label(TypeName(o), HandleOf(o))];
        o->close();
    }
    return labels;
}

NSDictionary* ReadState() {
    AcApDocument* active = acDocManager->curDocument();
    NSMutableArray* documents = [NSMutableArray array];
    for (auto it = acDocManager->getDocumentIterator(); !it->done(); it->step()) {
        AcApDocument* doc = it->document();
        if (!doc) continue;
        // A drawing a command is working in cannot be read now: the state is sent once it is free again.
        if (acDocManager->lockDocument(doc, AcAp::kRead, nullptr, nullptr, false) != Acad::eOk) return nil;
        @try {
            [documents addObject:Drawing(doc)];
        } @catch (NSException* ex) {
            LogDebug(@"state", [NSString stringWithFormat:@"could not read %@: %@", DrawingName(doc), ex.reason]);
        }
        acDocManager->unlockDocument(doc);
    }
    return @{
        @"application": Product(), @"documents": documents,
        @"active_document": active ? DrawingName(active) : (id)NSNull.null,
        @"command": RunningCommand(), @"space": Space(), @"modes": Modes(),
        @"selection": active ? SelectionLabels() : @[],
    };
}

NSString* Look() {
    int count = 0;
    for (auto it = acDocManager->getDocumentIterator(); !it->done(); it->step()) ++count;
    AcApDocument* active = acDocManager->curDocument();
    NSMutableArray* parts = [NSMutableArray arrayWithObjects:@(count).stringValue,
        active ? Str(active->fileName()) : @"", RunningCommand(), Space(),
        [NSString stringWithFormat:@"%d/%d/%d/%d/%d/%d", IntVar(L"OSMODE"), IntVar(L"ORTHOMODE"),
         IntVar(L"AUTOSNAP"), IntVar(L"DYNMODE"), IntVar(L"GRIDMODE"), IntVar(L"SNAPMODE")], nil];
    AcDbObjectIdArray ids = Selected();
    for (int i = 0; i < ids.length(); ++i) [parts addObject:HandleText(ids[i].handle())];
    return [parts componentsJoinedByString:@"|"];
}

}  // namespace apex
