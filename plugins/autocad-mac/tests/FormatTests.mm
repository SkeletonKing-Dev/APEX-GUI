// Unit tests of the plugin's parts that need no AutoCAD (Format.mm), the same cases as
// plugins/autocad/tests/DockTests.cs. Run: bash plugins/autocad-mac/build.sh test
// RESOURCES (AutoCAD's Contents/Resources) adds the Tool Sets and menu catalog tests; they are skipped without it.
#import "../Format.h"
#include <Carbon/Carbon.h>
#include <cstdio>

using namespace apex;

static int failures = 0, checks = 0;

#define CHECK(cond) Check((cond), #cond, __LINE__)
static void Check(bool ok, const char* what, int line) {
    ++checks;
    if (!ok) {
        ++failures;
        std::printf("FAIL line %d: %s\n", line, what);
    }
}
static void Equal(NSString* expected, NSString* actual, int line) {
    ++checks;
    if (![expected isEqualToString:actual ?: @"(nil)"]) {
        ++failures;
        std::printf("FAIL line %d:\n  expected: %s\n  actual:   %s\n", line, expected.UTF8String, (actual ?: @"(nil)").UTF8String);
    }
}
#define EQUAL(expected, actual) Equal((expected), (actual), __LINE__)
#define CONTAINS(text, part) Check([(text) containsString:(part)], "contains " #part, __LINE__)

static id Parse(NSString* json) {
    return [NSJSONSerialization JSONObjectWithData:[json dataUsingEncoding:NSUTF8StringEncoding] options:0 error:nil];
}

static void Commands() {
    NSDictionary* cases = @{@"^C^C_circle": @"CIRCLE", @"^C^C_circle _2p": @"CIRCLE", @"'_.zoom _e": @"ZOOM",
                            @"^C^C_-layer": @"LAYER", @"^C^C._rectang": @"RECTANG", @"": @"", @"^C^C": @""};
    for (NSString* macro in cases) EQUAL(cases[macro], CommandOfMacro(macro));
}

static void Numbers() {
    EQUAL(@"80", Num(80.0));
    EQUAL(@"0.3333", Num(1.0 / 3));
    EQUAL(@"0", Num(-0.00001));
    EQUAL(@"(0, 12.5)", Pt(0, 12.5));
    CHECK(Deg(M_PI / 2) == 90.0);
    EQUAL(@"{\"a\":[1,2.5,\"x\"]}", Json(@{@"a": @[@1, @2.5, @"x"]}));
}

static void Settings() {
    CHECK([OsnapModes(1 | 4 | 32) isEqualToArray:(@[@"Endpoint", @"Center", @"Intersection"])]);
    CHECK(OsnapOn(37));
    CHECK(!OsnapOn(37 | 16384));   // F3 off keeps the modes
    CHECK(!OsnapOn(0));
    EQUAL(@"mm", Units(4));
    EQUAL(@"in", Units(1));
    EQUAL(@"unitless", Units(0));
}

static void Aliases() {
    auto aliases = ReadPgp(@"; Program aliases\r\nL,        *LINE\r\nC,        *CIRCLE\r\nCIR,      *CIRCLE\r\nnot an alias\n");
    CHECK([aliases[@"CIRCLE"] isEqualToArray:(@[@"C", @"CIR"])]);
    EQUAL(@"L", Typed(@"LINE", aliases));
    EQUAL(@"RECTANG", Typed(@"RECTANG", aliases));
    EQUAL(@"MOVE", Typed(@"MOVE", nil));
}

static void Shortcuts() {
    struct { NSString* text; int modifiers; int key; } good[] = {
        {@"Alt+Space", ShortcutOption, kVK_Space},
        {@"Ctrl+Shift+V", ShortcutCmd | ShortcutShift, kVK_ANSI_V},   // Qt on macOS: Ctrl is Command
        {@"ctrl+alt+f9", ShortcutCmd | ShortcutOption, kVK_F9},
        {@"Meta+1", ShortcutControl, kVK_ANSI_1},                       // Qt on macOS: Meta is Control
        {@"F12", 0, kVK_F12},
        {@"Ctrl+PgDown", ShortcutCmd, kVK_PageDown},
        {@"Alt+`", ShortcutOption, kVK_ANSI_Grave},
    };
    for (auto& c : good) {
        Shortcut s = ParseShortcut(c.text);
        Check(s.modifiers == c.modifiers && s.keyCode == c.key, c.text.UTF8String, __LINE__);
    }
    for (NSString* text in @[@"", @"Ctrl+K, Ctrl+V", @"Hyper+Space", @"Alt+F25", @"Alt+"])
        Check(ParseShortcut(text).keyCode == -1, text.UTF8String, __LINE__);
    CHECK(ParseShortcut(nil).keyCode == -1);
    EQUAL(@"Option+Space", ShortcutText(@"Alt+Space"));
    EQUAL(@"Cmd+Shift+V", ShortcutText(@"Ctrl+Shift+V"));
}

static void Labels() {
    EQUAL(@"Multiline Text", CleanLabel(@"Multiline\nText "));
    EQUAL(@"Open", CleanLabel(@"&Open..."));
    EQUAL(@"a &lt;b&gt; &amp; c", Escape(@"a <b> & c"));
}

static NSString* const Frame = @"{\"op\": \"overlay\", \"seq\": 3, \"steps\": ["
    "{\"id\": \"guide:chat\", \"kind\": \"chat\", \"priority\": 1, \"payload\": {"
    "  \"backend\": \"qwen\", \"status\": {\"state\": \"idle\", \"text\": \"\"},"
    "  \"active\": {\"turn\": 2, \"index\": 1, \"furthest\": 1},"
    "  \"turns\": ["
    "    {\"id\": 1, \"role\": \"user\", \"origin\": \"autocad\", \"text\": \"draw a <plate>\"},"
    "    {\"id\": 2, \"role\": \"guide\", \"title\": \"Plate\", \"steps\": ["
    "      {\"instruction\": \"Start Rectangle (type REC).\"}, {\"instruction\": \"Type 0,0.\"},"
    "      {\"instruction\": \"Type @80,50.\"}],"
    "     \"sources\": [{\"title\": \"Rectangles and polygons in AutoCAD\"}]},"
    "    {\"id\": 3, \"role\": \"guide\", \"kind\": \"note\", \"text\": \"Step skipped\"}]}},"
    "{\"id\": \"guide:panel\", \"kind\": \"panel\", \"priority\": 3, \"payload\": {\"lines\": [\"Step 2/3\", \"Type 0,0.\"]}},"
    "{\"id\": \"guide:tool\", \"kind\": \"highlight\", \"priority\": 5, \"payload\": {\"tool\": \"RECTANG\", \"subtle\": false}}]}";

static void Chat() {
    NSDictionary* chat = nil;
    NSArray<NSString*>* lines = nil;
    NSString* tool = nil;
    ReadFrame(Parse(Frame), &chat, &lines, &tool);
    CHECK([chat isKindOfClass:NSDictionary.class]);
    CHECK([lines isEqualToArray:(@[@"Step 2/3", @"Type 0,0."])]);
    EQUAL(@"RECTANG", tool);
    CHECK(HasPlan(chat));
    EQUAL(@"Model: qwen", ChatStatus(chat));

    NSString* html = ChatHtml(chat);
    CONTAINS(html, @"<span style='color:gray'>you:</span> <b>draw a &lt;plate&gt;</b>");
    CONTAINS(html, @"<u>Plate</u>");
    CONTAINS(html, @"<a href='goto:0' style='text-decoration:none;color:inherit'><span style='color:gray'>&#10003; Start Rectangle (type REC).</span></a>");
    CONTAINS(html, @"<a href='goto:1' style='text-decoration:none;color:inherit'><b>&#9654; Type 0,0.</b></a>");
    CONTAINS(html, @"<li>Type @80,50.</li>");   // beyond furthest: no link
    CONTAINS(html, @"Sources: Rectangles and polygons in AutoCAD");
    CONTAINS(html, @"<i>Step skipped</i>");
    CONTAINS(ChatPage(html), @"id='end'");

    EQUAL(ChatEmpty, ChatHtml(nil));
    EQUAL(ChatEmpty, ChatHtml(Parse(@"{\"turns\": []}")));
    CONTAINS(ChatHtml(Parse(@"{\"turns\": [], \"status\": {\"state\": \"thinking\", \"text\": \"Planning\"}}")), @"Thinking...");
    EQUAL(@"Planning", ChatStatus(Parse(@"{\"status\": {\"state\": \"thinking\", \"text\": \"Planning\"}}")));
    CONTAINS(ChatHtml(Parse(@"{\"turns\": [{\"role\": \"guide\", \"kind\": \"error\", \"text\": \"bad key\"}]}")),
             @"color:#c62828'>Error: bad key");
    CHECK(!HasPlan(Parse(@"{\"active\": null}")));

    NSArray* step = @[@"Step 1/3", @"Start Rectangle (type REC)."];
    EQUAL(@"Step 1/3\nStart Rectangle (type REC).\nTool: Rectangle. Where: Tool Sets > Drafting > Draw, or type REC",
          StepText(step, @"Tool: Rectangle. Where: Tool Sets > Drafting > Draw, or type REC"));
    EQUAL(@"Step 1/3\nStart Rectangle (type REC).", StepText(step, @""));
    EQUAL(@"", StepText(@[], @"x"));
}

// The real Tool Sets and menus of the installed AutoCAD for Mac.
static void Catalog(NSString* resources) {
    NSArray<ApexButton*>* buttons = ReadCatalog(resources);
    CHECK(buttons.count > 300);
    NSDictionary* aliases = ReadPgp(@"L, *LINE\nREC, *RECTANG\nC, *CIRCLE\n");
    EQUAL(@"Tool: Line. Where: Tool Sets > Drafting > Draw, or Draw menu > Line, or type L", Where(buttons, @"LINE", aliases));
    EQUAL(@"Tool: Rectangle. Where: Tool Sets > Drafting > Draw (Polygonal drop-down), or Draw menu > Rectangle, or type REC",
          Where(buttons, @"RECTANG", aliases));
    EQUAL(@"Tool: Circle. Where: Tool Sets > Drafting > Draw (Circle drop-down > Center, Radius), or Draw menu > Circle > "
          "Center, Radius, or type C", Where(buttons, @"CIRCLE", aliases));
    NSDictionary* message = CommandsMessage(buttons, @"1.0");
    EQUAL(@"cad_commands", message[@"op"]);
    CHECK(message[@"labels"][@"LINE"] != nil);
    CHECK([message[@"toolbar"][@"RECTANG"] isKindOfClass:NSArray.class]);
    ApexButton* menu = MainButton(buttons, @"CIRCLE", YES);
    CHECK(menu.menu && [menu.group isEqualToString:@"Draw > Circle"]);
}

int main() {
    @autoreleasepool {
        Commands();
        Numbers();
        Settings();
        Aliases();
        Shortcuts();
        Labels();
        Chat();
        NSString* resources = NSProcessInfo.processInfo.environment[@"RESOURCES"];
        if ([NSFileManager.defaultManager fileExistsAtPath:[resources stringByAppendingPathComponent:@"MenuGroup.cui"]])
            Catalog(resources);
        else
            std::printf("skipped the catalog tests: no AutoCAD Resources folder (RESOURCES)\n");
        std::printf("%d checks, %d failed\n", checks, failures);
        return failures ? 1 : 0;
    }
}
