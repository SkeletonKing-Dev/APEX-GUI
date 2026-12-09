// The APEX palette, as Dock.cs in the Windows plugin and the QCAD and FreeCAD docks: status line, the shared
// conversation (steps link to goto), the current step with where to find its tool, Back / Next / Stop / Clear
// and the ask box. A floating panel beside AutoCAD's own palettes. Main thread only.
#import "Apex.h"
#import <WebKit/WebKit.h>

using namespace apex;

@interface ApexDock () <WKNavigationDelegate, NSWindowDelegate, NSTextFieldDelegate>
@end

@implementation ApexDock {
    ApexGuide _guide;
    NSString* _host;
    int _port;
    NSPanel* _panel;
    NSTextField* _status;
    WKWebView* _chat;
    NSTextField* _step;
    NSBox* _stepBox;
    NSTextField* _askBox;
    NSButton* _askButton;
    NSStackView* _askRow;
    NSMutableDictionary<NSString*, NSButton*>* _nav;
    NSString* _shownChat;
    BOOL _connected, _hasPlan, _visible;
}

static NSTextField* Label() {
    NSTextField* label = [NSTextField wrappingLabelWithString:@""];
    label.selectable = NO;
    label.font = [NSFont systemFontOfSize:NSFont.smallSystemFontSize + 1];
    [label setContentCompressionResistancePriority:NSLayoutPriorityDefaultLow forOrientation:NSLayoutConstraintOrientationHorizontal];
    return label;
}

static NSColor* Hex(unsigned rgb) {
    return [NSColor colorWithSRGBRed:((rgb >> 16) & 255) / 255.0 green:((rgb >> 8) & 255) / 255.0 blue:(rgb & 255) / 255.0 alpha:1];
}

- (instancetype)initWithGuide:(ApexGuide)guide host:(NSString*)host port:(int)port {
    if (!(self = [super init])) return nil;
    _guide = [guide copy];
    _host = [host copy];
    _port = port;
    _nav = [NSMutableDictionary dictionary];

    _panel = [[NSPanel alloc] initWithContentRect:NSMakeRect(0, 0, 320, 520)
                                        styleMask:NSWindowStyleMaskTitled | NSWindowStyleMaskClosable | NSWindowStyleMaskResizable
                                                  | NSWindowStyleMaskUtilityWindow
                                          backing:NSBackingStoreBuffered defer:NO];
    _panel.title = @"APEX";
    _panel.floatingPanel = YES;
    _panel.hidesOnDeactivate = YES;
    _panel.becomesKeyOnlyIfNeeded = YES;   // AutoCAD keeps the keyboard until the ask box is clicked
    _panel.releasedWhenClosed = NO;
    _panel.minSize = NSMakeSize(260, 320);
    _panel.delegate = self;
    _panel.identifier = @"ApexDock";
    [_panel setFrameAutosaveName:@"ApexDock"];

    _status = Label();
    _status.identifier = @"ApexStatus";

    WKWebViewConfiguration* config = [[WKWebViewConfiguration alloc] init];
    config.websiteDataStore = WKWebsiteDataStore.nonPersistentDataStore;
    _chat = [[WKWebView alloc] initWithFrame:NSMakeRect(0, 0, 300, 300) configuration:config];
    _chat.identifier = @"ApexChat";
    _chat.navigationDelegate = self;
    _chat.allowsBackForwardNavigationGestures = NO;
    [_chat.heightAnchor constraintGreaterThanOrEqualToConstant:120].active = YES;
    [_chat setContentHuggingPriority:NSLayoutPriorityDefaultLow forOrientation:NSLayoutConstraintOrientationVertical];

    _step = Label();
    _step.identifier = @"ApexStep";
    _step.textColor = Hex(0x10302e);
    _stepBox = [[NSBox alloc] init];
    _stepBox.boxType = NSBoxCustom;
    _stepBox.borderWidth = 0;
    _stepBox.cornerRadius = 4;
    _stepBox.fillColor = Hex(0xeaf2ff);
    _stepBox.contentViewMargins = NSMakeSize(6, 6);
    _stepBox.titlePosition = NSNoTitle;
    _stepBox.contentView = _step;
    _stepBox.hidden = YES;

    NSStackView* navRow = [[NSStackView alloc] init];
    navRow.orientation = NSUserInterfaceLayoutOrientationHorizontal;
    for (NSString* name in @[@"Back", @"Next", @"Stop", @"Clear"]) {
        NSButton* b = [NSButton buttonWithTitle:name target:self action:@selector(navClicked:)];
        b.identifier = [@"Apex" stringByAppendingString:name];
        b.bezelStyle = NSBezelStyleRounded;
        _nav[name] = b;
        [navRow addArrangedSubview:b];
    }

    _askBox = [[NSTextField alloc] init];
    _askBox.identifier = @"ApexAsk";
    _askBox.placeholderString = @"Ask APEX, e.g. draw an 80 by 50 plate with a centred hole";
    _askBox.target = self;
    _askBox.action = @selector(askClicked:);   // Return
    _askBox.delegate = self;
    [_askBox setContentHuggingPriority:NSLayoutPriorityDefaultLow forOrientation:NSLayoutConstraintOrientationHorizontal];
    _askButton = [NSButton buttonWithTitle:@"Ask" target:self action:@selector(askClicked:)];
    _askButton.identifier = @"ApexAskButton";
    _askRow = [NSStackView stackViewWithViews:@[_askBox, _askButton]];
    _askRow.orientation = NSUserInterfaceLayoutOrientationHorizontal;

    NSStackView* root = [NSStackView stackViewWithViews:@[_status, _chat, _stepBox, navRow, _askRow]];
    root.orientation = NSUserInterfaceLayoutOrientationVertical;
    root.alignment = NSLayoutAttributeLeading;
    root.spacing = 6;
    root.edgeInsets = NSEdgeInsetsMake(8, 8, 8, 8);
    root.translatesAutoresizingMaskIntoConstraints = NO;
    for (NSView* v in @[_status, _chat, _stepBox, _askRow])
        [v.widthAnchor constraintEqualToAnchor:root.widthAnchor constant:-16].active = YES;
    NSView* content = _panel.contentView;
    [content addSubview:root];
    [NSLayoutConstraint activateConstraints:@[
        [root.leadingAnchor constraintEqualToAnchor:content.leadingAnchor],
        [root.trailingAnchor constraintEqualToAnchor:content.trailingAnchor],
        [root.topAnchor constraintEqualToAnchor:content.topAnchor],
        [root.bottomAnchor constraintEqualToAnchor:content.bottomAnchor],
    ]];
    [self setChat:ChatEmpty];
    [self updateControls];
    return self;
}

- (void)place {
    // First use: on the right of AutoCAD's main window; later the saved frame.
    if ([NSUserDefaults.standardUserDefaults objectForKey:@"NSWindow Frame ApexDock"]) return;
    NSWindow* main = NSApp.mainWindow ?: NSApp.windows.firstObject;
    NSRect area = main ? main.frame : NSScreen.mainScreen.visibleFrame;
    NSRect f = _panel.frame;
    f.size.height = MIN(560, area.size.height - 80);
    f.origin.x = NSMaxX(area) - f.size.width - 24;
    f.origin.y = NSMaxY(area) - f.size.height - 80;
    [_panel setFrame:f display:NO];
}

- (void)show {
    if (!_visible) [self place];
    _visible = YES;
    [_panel orderFront:nil];
}

- (void)close {
    _visible = NO;
    [_panel orderOut:nil];
}

- (void)windowWillClose:(NSNotification*)note { _visible = NO; }

- (BOOL)connected { return _connected; }

- (void)addToAskRow:(NSView*)view { [_askRow addArrangedSubview:view]; }

// APEXASK and APEXGUIDE: the same as typing in the ask box or clicking a button.
- (void)askText:(NSString*)text {
    _askBox.stringValue = text ?: @"";
    [self ask];
}

- (BOOL)press:(NSString*)name {
    NSButton* b = _nav[name];
    if (!b || !b.enabled) return NO;
    [self navClicked:b];
    return YES;
}

- (void)navClicked:(NSButton*)sender {
    for (NSString* name in _nav)
        if (_nav[name] == sender) _guide(name.lowercaseString, nil);
}

- (void)askClicked:(id)sender { [self ask]; }

- (void)ask {
    NSString* text = [_askBox.stringValue stringByTrimmingCharactersInSet:NSCharacterSet.whitespaceAndNewlineCharacterSet];
    if (!text.length || !_connected) return;
    _askBox.stringValue = @"";
    _guide(@"ask", @{@"text": text});
}

// Links in the conversation: goto:N jumps to step N; nothing else is followed.
- (void)webView:(WKWebView*)webView decidePolicyForNavigationAction:(WKNavigationAction*)action
    decisionHandler:(void (^)(WKNavigationActionPolicy))decide {
    NSURL* url = action.request.URL;
    NSString* scheme = url.scheme.lowercaseString ?: @"";
    if ([scheme isEqualToString:@"about"]) { decide(WKNavigationActionPolicyAllow); return; }   // the page itself
    decide(WKNavigationActionPolicyCancel);
    if ([scheme isEqualToString:@"goto"]) {
        NSString* rest = [url.absoluteString substringFromIndex:5];
        rest = [rest stringByTrimmingCharactersInSet:[NSCharacterSet characterSetWithCharactersInString:@"/"]];
        NSScanner* scanner = [NSScanner scannerWithString:rest];
        NSInteger index;
        if ([scanner scanInteger:&index] && scanner.atEnd) _guide(@"goto", @{@"index": @(index)});
    }
}

- (void)webView:(WKWebView*)webView didFinishNavigation:(WKNavigation*)navigation {
    [webView evaluateJavaScript:@"var e=document.getElementById('end'); if (e) e.scrollIntoView(false);" completionHandler:nil];
}

- (void)setChat:(NSString*)body {
    if ([body isEqualToString:_shownChat]) return;
    _shownChat = [body copy];
    [_chat loadHTMLString:ChatPage(body) baseURL:nil];
}

- (void)setStatus:(NSString*)text { _status.stringValue = text ?: @""; }

- (void)setConnected:(BOOL)value {
    _connected = value;
    if (value) _status.stringValue = @"Connected to APEX.";
    [self updateControls];
}

- (void)updateControls {
    _askBox.enabled = _connected;
    _askButton.enabled = _connected;
    _nav[@"Back"].enabled = _connected && _hasPlan;
    _nav[@"Next"].enabled = _connected && _hasPlan;
    _nav[@"Stop"].enabled = _connected && _hasPlan;
    _nav[@"Clear"].enabled = _connected;
    if (!_connected)
        _status.stringValue = [NSString stringWithFormat:@"APEX is not running; connecting to %@:%d...", _host, _port];
    if (self.controlsChanged) self.controlsChanged();
}

// An overlay frame: the conversation, the current step and where to find its tool.
- (void)applyChat:(NSDictionary*)chat lines:(NSArray<NSString*>*)lines where:(NSString*)where {
    [self setChat:ChatHtml(chat)];
    _status.stringValue = ChatStatus(chat);
    _hasPlan = HasPlan(chat);
    _step.stringValue = StepText(lines, where);
    _stepBox.hidden = _step.stringValue.length == 0;
    [self show];
    [self updateControls];
}

// What the dock shows, for the smoke test (APEXDOCKSTATE).
- (NSMutableDictionary*)describe {
    return [@{
        @"visible": @(_visible), @"status": _status.stringValue, @"step": _stepBox.hidden ? @"" : _step.stringValue,
        @"chat": _shownChat ?: @"", @"ask_enabled": @(_askBox.enabled), @"next_enabled": @(_nav[@"Next"].enabled),
    } mutableCopy];
}

@end
