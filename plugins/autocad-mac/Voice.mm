// Push-to-talk, as Voice.cs in the Windows plugin and the FreeCAD and QCAD docks: audio is recorded only while
// Hold to Ask or the voice shortcut is held (at most 20 s), sent to APEX on this computer for transcription
// ({"op": "guide", "action": "ask_audio"}) and not stored. The recorder is apex-record (built with the APEX
// desktop app), which writes 16 kHz mono signed 16-bit PCM to stdout until it is stopped. AutoCAD runs it, so
// macOS asks whether AutoCAD may use the microphone. Main thread only.
#import "Apex.h"
#include <signal.h>

using namespace apex;

static const int Rate = 16000;
static const int MaxSeconds = 20;
static const NSUInteger MaxBytes = Rate * 2 * MaxSeconds;
static const NSUInteger MinBytes = Rate / 2;          // a quarter of a second
static NSString* const DefaultShortcut = @"Alt+Space"; // Option+Space, unless the APEX app set another
static NSString* const RecorderName = @"apex-record";
static const double ShortcutReadSeconds = 1.2;        // the APEX app's setting is re-read this often

// A button that reports press and release (an NSButton only reports the click).
@interface ApexHoldButton : NSButton
@property(copy) void (^pressed)(void);
@property(copy) void (^released)(void);
@end

@implementation ApexHoldButton
- (void)mouseDown:(NSEvent*)event {
    if (!self.enabled) return;
    self.highlighted = YES;
    if (self.pressed) self.pressed();
}
- (void)mouseUp:(NSEvent*)event {
    self.highlighted = NO;
    if (self.released) self.released();
}
@end

// One recording.
@interface ApexTake : NSObject
@property(strong) NSTask* task;
@property(strong) NSMutableData* pcm;
@property(copy) NSString* errors;
@property BOOL submit, cancelled, stopping;
@property(strong) NSDate* started;
@end
@implementation ApexTake
@end

@implementation ApexVoice {
    __weak ApexDock* _dock;
    void (^_send)(NSString*);
    ApexHoldButton* _button;
    ApexTake* _rec;
    id _monitor;
    unsigned short _heldKey;   // the shortcut's key while it is held (0xFFFF: none)
    NSString* _shortcutText;
    Shortcut _shortcut;
    NSDate* _shortcutRead;
}

- (instancetype)initWithDock:(ApexDock*)dock send:(void (^)(NSString*))send {
    if (!(self = [super init])) return nil;
    _dock = dock;
    _send = [send copy];
    _heldKey = 0xFFFF;
    _shortcutText = @"";
    [self readShortcut];
    _button = [ApexHoldButton buttonWithTitle:@"Hold to Ask" target:nil action:nil];
    _button.identifier = @"ApexVoice";
    __weak ApexVoice* weakSelf = self;
    _button.pressed = ^{ [weakSelf start]; };
    _button.released = ^{ [weakSelf stop:YES]; };
    [self updateTooltip];
    [dock addToAskRow:_button];
    dock.controlsChanged = ^{ [weakSelf updateButton]; };
    _monitor = [NSEvent addLocalMonitorForEventsMatchingMask:NSEventMaskKeyDown | NSEventMaskKeyUp
                                                     handler:^NSEvent*(NSEvent* event) {
                                                         ApexVoice* me = weakSelf;
                                                         return me ? [me key:event] : event;
                                                     }];
    [self updateButton];
    return self;
}

- (void)dispose {
    if (_monitor) [NSEvent removeMonitor:_monitor];
    _monitor = nil;
    [self cancel];
}

- (BOOL)recording { return _rec != nil; }

// apex-record: APEX_RECORDER, else next to this plugin, else on PATH.
+ (NSString*)findRecorder {
    NSFileManager* fm = NSFileManager.defaultManager;
    NSString* own = NSProcessInfo.processInfo.environment[@"APEX_RECORDER"];
    if (own.length) return [fm isExecutableFileAtPath:own] ? own : nil;
    NSMutableArray* dirs = [NSMutableArray array];
    NSString* bundle = [NSBundle bundleForClass:ApexVoice.class].bundlePath;
    if (bundle.length) {
        [dirs addObject:bundle.stringByDeletingLastPathComponent];
        [dirs addObject:[bundle stringByAppendingPathComponent:@"Contents/MacOS"]];
    }
    NSString* path = NSProcessInfo.processInfo.environment[@"PATH"] ?: @"";
    [dirs addObjectsFromArray:[path componentsSeparatedByString:@":"]];
    [dirs addObjectsFromArray:@[@"/Applications/APEX-GUI.app/Contents/MacOS", @"/usr/local/bin", @"/opt/homebrew/bin"]];
    for (NSString* dir in dirs) {
        if (!dir.length) continue;
        NSString* candidate = [dir stringByAppendingPathComponent:RecorderName];
        if ([fm isExecutableFileAtPath:candidate]) return candidate;
    }
    return nil;
}

// The shortcut set in the APEX desktop app's Voice settings (QSettings "APEX" / "APEX-GUI", key
// voice/shortcut, kept by Qt in the com.apex.APEX-GUI preferences as "voice.shortcut"), else Option+Space.
- (void)readShortcut {
    _shortcutRead = [NSDate date];
    NSString* text = DefaultShortcut;
    CFStringRef domain = CFSTR("com.apex.APEX-GUI");
    CFPreferencesAppSynchronize(domain);
    CFPropertyListRef value = CFPreferencesCopyAppValue(CFSTR("voice.shortcut"), domain);
    if (value) {
        if (CFGetTypeID(value) == CFStringGetTypeID()) {
            NSString* s = [(__bridge NSString*)value stringByTrimmingCharactersInSet:NSCharacterSet.whitespaceCharacterSet];
            if (s.length) text = s;
        }
        CFRelease(value);
    }
    if ([text isEqualToString:_shortcutText]) return;
    Shortcut parsed = ParseShortcut(text);
    if (parsed.keyCode < 0) {
        LogWarn(@"voice", [NSString stringWithFormat:@"voice shortcut %@ is not a single key combination; using %@",
                                                     text, ShortcutText(DefaultShortcut)]);
        text = DefaultShortcut;
        parsed = ParseShortcut(text);
    }
    if (_heldKey != 0xFFFF) {
        _heldKey = 0xFFFF;
        [self cancel];
    }
    _shortcutText = text;
    _shortcut = parsed;
    [self updateTooltip];
}

- (void)updateTooltip {
    _button.toolTip = [NSString stringWithFormat:@"Hold while you speak (up to %d s), release to ask. Or hold %@. "
                                                  "Transcribed by APEX on this computer.",
                                                 MaxSeconds, ShortcutText(_shortcutText)];
}

- (void)updateButton {
    _button.enabled = self.recording || (_dock.connected && [ApexVoice findRecorder] != nil);
}

// ----- recording ---------------------------------------------------------------------------------

- (BOOL)start {
    ApexDock* dock = _dock;
    if (!dock.connected || _rec) return NO;
    NSString* recorder = [ApexVoice findRecorder];
    if (!recorder) {
        [dock setStatus:@"Voice needs the APEX microphone recorder (apex-record), which comes with the APEX app. "
                         "Put it next to ApexAutoCAD.bundle or on PATH."];
        return NO;
    }
    ApexTake* r = [[ApexTake alloc] init];
    r.started = [NSDate date];
    r.pcm = [NSMutableData data];
    r.errors = @"";
    NSTask* task = [[NSTask alloc] init];
    task.executableURL = [NSURL fileURLWithPath:recorder];
    NSPipe* out = [NSPipe pipe];
    NSPipe* err = [NSPipe pipe];
    task.standardOutput = out;
    task.standardError = err;
    task.standardInput = [NSFileHandle fileHandleWithNullDevice];
    NSError* error = nil;
    if (![task launchAndReturnError:&error]) {
        [dock setStatus:[NSString stringWithFormat:@"Could not start the microphone recorder (%@).", recorder]];
        LogWarn(@"voice", [NSString stringWithFormat:@"could not start %@: %@", recorder, error.localizedDescription]);
        return NO;
    }
    r.task = task;
    _rec = r;
    NSFileHandle* errHandle = err.fileHandleForReading;
    errHandle.readabilityHandler = ^(NSFileHandle* h) {
        NSData* data = h.availableData;
        if (!data.length) { h.readabilityHandler = nil; return; }
        NSString* text = [[NSString alloc] initWithData:data encoding:NSUTF8StringEncoding];
        NSArray* lines = [text componentsSeparatedByCharactersInSet:NSCharacterSet.newlineCharacterSet];
        for (NSString* line in lines) {
            NSString* t = [line stringByTrimmingCharactersInSet:NSCharacterSet.whitespaceCharacterSet];
            if (t.length) @synchronized(r) { r.errors = t; }
        }
    };
    NSFileHandle* outHandle = out.fileHandleForReading;
    __weak ApexVoice* weakSelf = self;
    [NSThread detachNewThreadWithBlock:^{
        // The recorder's output until it ends.
        @try {
            while (true) {
                NSData* data = [outHandle readDataUpToLength:8192 error:nil];
                if (!data.length) break;
                @synchronized(r) {
                    NSUInteger room = MaxBytes > r.pcm.length ? MaxBytes - r.pcm.length : 0;
                    if (room) [r.pcm appendBytes:data.bytes length:MIN(room, data.length)];
                }
            }
        } @catch (NSException*) {
        }
        [r.task waitUntilExit];
        dispatch_async(dispatch_get_main_queue(), ^{ [weakSelf done:r]; });
    }];
    _button.title = @"Listening...";
    [dock setStatus:@"Listening... release to ask."];
    [self updateButton];
    return YES;
}

// Released: send the recording (send) or drop it.
- (void)stop:(BOOL)send {
    ApexTake* r = _rec;
    if (!r || r.stopping) return;
    r.stopping = YES;
    r.submit = send;
    r.cancelled = !send;
    if (r.task.running) kill(r.task.processIdentifier, SIGTERM);
}

- (void)cancel { [self stop:NO]; }

- (void)done:(ApexTake*)r {
    if (_rec == r) _rec = nil;
    _button.title = @"Hold to Ask";
    _button.highlighted = NO;
    [self updateButton];
    NSData* pcm;
    NSString* errors;
    @synchronized(r) {
        pcm = [r.pcm copy];
        errors = r.errors ?: @"";
    }
    if (pcm.length % 2 == 1) pcm = [pcm subdataWithRange:NSMakeRange(0, pcm.length - 1)];
    ApexDock* dock = _dock;
    if (r.cancelled) return;
    if (!r.submit) {
        [dock setStatus:[@"Microphone recording ended. " stringByAppendingString:errors.length ? errors : @"Check the input device."]];
        LogWarn(@"voice", [@"recorder stopped by itself: " stringByAppendingString:errors.length ? errors : @"no message"]);
    } else if (pcm.length < MinBytes) {
        [dock setStatus:[NSString stringWithFormat:@"Too short: hold Hold to Ask (or %@) while you speak.", ShortcutText(_shortcutText)]];
    } else if (dock.connected) {
        _send([pcm base64EncodedStringWithOptions:0]);
        [dock setStatus:@"Sending recording for local transcription..."];
        LogDebug(@"voice", [NSString stringWithFormat:@"sent %lu bytes of audio", (unsigned long)pcm.length]);
    } else {
        [dock setStatus:@"APEX is not connected; the recording was not sent."];
    }
}

// Every tick: the 20 s limit, AutoCAD losing the focus while the shortcut is held, the APEX app's setting.
- (void)tick {
    if (_rec && !_rec.stopping && -[_rec.started timeIntervalSinceNow] >= MaxSeconds) [self stop:YES];
    if (_heldKey != 0xFFFF && !NSApp.active) {
        _heldKey = 0xFFFF;
        [self cancel];
    }
    if (-[_shortcutRead timeIntervalSinceNow] >= ShortcutReadSeconds) [self readShortcut];
}

// ----- the shortcut ------------------------------------------------------------------------------

static int Modifiers(NSEventModifierFlags flags) {
    int m = 0;
    if (flags & NSEventModifierFlagCommand) m |= ShortcutCmd;
    if (flags & NSEventModifierFlagOption) m |= ShortcutOption;
    if (flags & NSEventModifierFlagShift) m |= ShortcutShift;
    if (flags & NSEventModifierFlagControl) m |= ShortcutControl;
    return m;
}

// A key event in AutoCAD: nil swallows it.
- (NSEvent*)key:(NSEvent*)event {
    @try {
        unsigned short key = event.keyCode;
        BOOL down = event.type == NSEventTypeKeyDown;
        if (_heldKey != 0xFFFF && key == _heldKey) {
            if (!down) {
                _heldKey = 0xFFFF;
                [self stop:YES];
            }
            return nil;   // key repeats neither start nor send again
        }
        if (!down || _shortcut.keyCode < 0 || key != _shortcut.keyCode
            || Modifiers(event.modifierFlags) != _shortcut.modifiers || !_dock.connected) return event;
        if (!event.ARepeat && [self start]) {
            _heldKey = key;
            [_dock show];
        }
        return nil;
    } @catch (NSException* ex) {
        LogDebug(@"voice", [@"key: " stringByAppendingString:ex.reason ?: @""]);
        return event;
    }
}

// For APEXDOCKSTATE.
- (NSDictionary*)describe {
    return @{
        @"enabled": @(_button.enabled), @"recording": @(self.recording), @"recorder": [ApexVoice findRecorder] ?: @"",
        @"shortcut": ShortcutText(_shortcutText),
    };
}

@end
