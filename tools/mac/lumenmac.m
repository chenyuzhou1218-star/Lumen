/* liblumenmac.dylib: the few things of the Mac that Lumen's Python cannot reach by itself. tools/make_mac.py compiles it into
   daemon/codedoctor/mac/, and codedoctor/mac/native.py calls it. Without it (a git checkout) Lumen runs with less.

     the desktop       its windows, pictures of them, mouse and keys (computer/macos.py), the keys that stop it
     a tool's window   a program of its own, laid over the room Lumen leaves for it and moving with it (desktop/macglue.py)
     notifications, the microphone, writing down what was said (desktop/macdesk.py, desktop/voice.py)
     the words on a scanned page (tools/codepdf/winocr.py)

   Places are in points from the top left corner of the main screen, as Qt has them. */
#import <AVFoundation/AVFoundation.h>
#import <Carbon/Carbon.h>
#import <Cocoa/Cocoa.h>
#import <ScreenCaptureKit/ScreenCaptureKit.h>
#import <Speech/Speech.h>
#import <UserNotifications/UserNotifications.h>
#import <Vision/Vision.h>
#import <dlfcn.h>

#define OUT __attribute__((visibility("default")))

extern AXError _AXUIElementGetWindow(AXUIElementRef element, CGWindowID *wid); /* which window of the screen this is */

static char *text(NSString *s) { return strdup(s.UTF8String ?: ""); }

static char *json(id value) {
    NSData *data = value ? [NSJSONSerialization dataWithJSONObject:value options:0 error:nil] : nil;
    return data ? text([[NSString alloc] initWithData:data encoding:NSUTF8StringEncoding]) : NULL;
}

static void on_main(dispatch_block_t work) {
    if (NSThread.isMainThread) work();
    else dispatch_async(dispatch_get_main_queue(), work);
}

OUT void lumen_free(void *p) { free(p); }

/* --- what the user allows ----------------------------------------------------------------------------------------------- */

/* Seeing the screen, acting in other programs: 1 when allowed. ask: the system's own window asks, the first time. */
OUT int lumen_may_see(int ask) {
    if (CGPreflightScreenCaptureAccess()) return 1;
    return ask ? CGRequestScreenCaptureAccess() : 0;
}

OUT int lumen_may_act(int ask) {
    if (AXIsProcessTrusted()) return 1;
    if (ask) AXIsProcessTrustedWithOptions((__bridge CFDictionaryRef) @{(__bridge id)kAXTrustedCheckOptionPrompt : @YES});
    return 0;
}

/* --- the windows of the desktop ------------------------------------------------------------------------------------------ */

/* Every window on the screen, topmost first: [{id, pid, app, title, layer, x, y, w, h}]. Titles only when the screen may be seen. */
OUT char *lumen_windows(void) {
    @autoreleasepool {
        NSArray *all = CFBridgingRelease(CGWindowListCopyWindowInfo(kCGWindowListOptionOnScreenOnly | kCGWindowListExcludeDesktopElements, kCGNullWindowID));
        NSMutableArray *out = [NSMutableArray array];
        for (NSDictionary *w in all) {
            CGRect r = CGRectZero;
            CGRectMakeWithDictionaryRepresentation((__bridge CFDictionaryRef)w[(__bridge id)kCGWindowBounds], &r);
            if ([w[(__bridge id)kCGWindowAlpha] doubleValue] <= 0.01) continue;
            [out addObject:@{
                @"id" : w[(__bridge id)kCGWindowNumber] ?: @0, @"pid" : w[(__bridge id)kCGWindowOwnerPID] ?: @0, @"app" : w[(__bridge id)kCGWindowOwnerName] ?: @"",
                @"title" : w[(__bridge id)kCGWindowName] ?: @"", @"layer" : w[(__bridge id)kCGWindowLayer] ?: @0, @"x" : @(r.origin.x), @"y" : @(r.origin.y),
                @"w" : @(r.size.width), @"h" : @(r.size.height)
            }];
        }
        return json(out);
    }
}

static id attribute(AXUIElementRef element, CFStringRef name) {
    CFTypeRef value = NULL;
    return AXUIElementCopyAttributeValue(element, name, &value) == kAXErrorSuccess ? CFBridgingRelease(value) : nil;
}

static AXUIElementRef window_of(pid_t pid, CGWindowID wanted) CF_RETURNS_RETAINED {
    AXUIElementRef app = AXUIElementCreateApplication(pid);
    AXUIElementSetMessagingTimeout(app, 1.5);
    AXUIElementRef found = NULL;
    for (id w in (NSArray *)attribute(app, kAXWindowsAttribute) ?: @[]) {
        CGWindowID wid = 0;
        if (_AXUIElementGetWindow((__bridge AXUIElementRef)w, &wid) == kAXErrorSuccess && wid == wanted) {
            found = (AXUIElementRef)CFRetain((__bridge CFTypeRef)w);
            break;
        }
    }
    CFRelease(app);
    return found;
}

/* The windows put away into the Dock: [{id, pid, app, title, x, y, w, h}]. */
OUT char *lumen_put_away(void) {
    @autoreleasepool {
        NSMutableArray *out = [NSMutableArray array];
        if (!AXIsProcessTrusted()) return json(out);
        for (NSRunningApplication *app in NSWorkspace.sharedWorkspace.runningApplications) {
            if (app.activationPolicy != NSApplicationActivationPolicyRegular || app.processIdentifier == getpid()) continue;
            AXUIElementRef element = AXUIElementCreateApplication(app.processIdentifier);
            AXUIElementSetMessagingTimeout(element, 0.4);
            for (id w in (NSArray *)attribute(element, kAXWindowsAttribute) ?: @[]) {
                AXUIElementRef one = (__bridge AXUIElementRef)w;
                CGWindowID wid = 0;
                if (![attribute(one, kAXMinimizedAttribute) boolValue] || _AXUIElementGetWindow(one, &wid) != kAXErrorSuccess) continue;
                CGPoint at = CGPointZero;
                CGSize size = CGSizeZero;
                id p = attribute(one, kAXPositionAttribute), s = attribute(one, kAXSizeAttribute);
                if (p) AXValueGetValue((__bridge AXValueRef)p, kAXValueTypeCGPoint, &at);
                if (s) AXValueGetValue((__bridge AXValueRef)s, kAXValueTypeCGSize, &size);
                [out addObject:@{
                    @"id" : @(wid), @"pid" : @(app.processIdentifier), @"app" : app.localizedName ?: @"", @"title" : attribute(one, kAXTitleAttribute) ?: @"",
                    @"x" : @(at.x), @"y" : @(at.y), @"w" : @(size.width), @"h" : @(size.height)
                }];
            }
            CFRelease(element);
        }
        return json(out);
    }
}

/* The window a click at this point would reach (what lets clicks through, like the Dock's wide window, is not it). 0: none. */
OUT unsigned lumen_window_at(double x, double y) {
    return (unsigned)[NSWindow windowNumberAtPoint:NSMakePoint(x, CGDisplayBounds(CGMainDisplayID()).size.height - y) belowWindowWithWindowNumber:0];
}

OUT int lumen_front_pid(void) { return NSWorkspace.sharedWorkspace.frontmostApplication.processIdentifier; }

/* 0: bring it back from the Dock; 1: to the front, with the keyboard; 2: close it as its red button does. */
OUT int lumen_window(int pid, unsigned wid, int what) {
    @autoreleasepool {
        AXUIElementRef w = window_of(pid, wid);
        if (!w) return 0;
        int done = 1;
        if ([attribute(w, kAXMinimizedAttribute) boolValue]) AXUIElementSetAttributeValue(w, kAXMinimizedAttribute, kCFBooleanFalse);
        if (what == 1) {
            AXUIElementRef app = AXUIElementCreateApplication(pid);
            AXUIElementSetAttributeValue(w, kAXMainAttribute, kCFBooleanTrue);
            done = AXUIElementPerformAction(w, kAXRaiseAction) == kAXErrorSuccess;
            AXUIElementSetAttributeValue(app, kAXFrontmostAttribute, kCFBooleanTrue);
            [[NSRunningApplication runningApplicationWithProcessIdentifier:pid] activateWithOptions:0];
            CFRelease(app);
        } else if (what == 2) {
            id button = attribute(w, kAXCloseButtonAttribute);
            done = button && AXUIElementPerformAction((__bridge AXUIElementRef)button, kAXPressAction) == kAXErrorSuccess;
        }
        CFRelease(w);
        return done;
    }
}

/* --- pictures ------------------------------------------------------------------------------------------------------------ */

static SCShareableContent *shareable(void) {
    __block SCShareableContent *got = nil;
    dispatch_semaphore_t ready = dispatch_semaphore_create(0);
    [SCShareableContent getShareableContentExcludingDesktopWindows:NO onScreenWindowsOnly:NO completionHandler:^(SCShareableContent *c, NSError *e) {
        got = c;
        dispatch_semaphore_signal(ready);
    }];
    dispatch_semaphore_wait(ready, dispatch_time(DISPATCH_TIME_NOW, 8 * NSEC_PER_SEC));
    return got;
}

static CGImageRef picture(SCContentFilter *filter, SCStreamConfiguration *how) CF_RETURNS_RETAINED {
    __block CGImageRef got = NULL;
    dispatch_semaphore_t ready = dispatch_semaphore_create(0);
    [SCScreenshotManager captureImageWithFilter:filter configuration:how completionHandler:^(CGImageRef image, NSError *e) {
        got = image ? CGImageRetain(image) : NULL;
        dispatch_semaphore_signal(ready);
    }];
    if (dispatch_semaphore_wait(ready, dispatch_time(DISPATCH_TIME_NOW, 8 * NSEC_PER_SEC)) != 0) return NULL;
    return got;
}

static SCStreamConfiguration *plain(size_t width, size_t height) {
    SCStreamConfiguration *how = [SCStreamConfiguration new];
    how.width = width;
    how.height = height;
    how.showsCursor = NO;
    how.captureResolution = SCCaptureResolutionBest;
    return how;
}

static CGContextRef canvas(size_t width, size_t height) CF_RETURNS_RETAINED {
    CGColorSpaceRef space = CGColorSpaceCreateWithName(kCGColorSpaceSRGB);
    CGContextRef c = CGBitmapContextCreate(NULL, width, height, 8, width * 4, space, (CGBitmapInfo)kCGImageAlphaNoneSkipLast);
    CGColorSpaceRelease(space);
    return c;
}

static unsigned char *pixels(CGContextRef c) {
    size_t size = CGBitmapContextGetBytesPerRow(c) * CGBitmapContextGetHeight(c);
    unsigned char *out = malloc(size);
    if (out) memcpy(out, CGBitmapContextGetData(c), size);
    CGContextRelease(c);
    return out;
}

/* A piece of the screen, one pixel for a point: width x height x RGBX. NULL when the system refused. */
OUT unsigned char *lumen_look(double x, double y, int width, int height) {
    @autoreleasepool {
        if (width < 1 || height < 1 || !CGPreflightScreenCaptureAccess()) return NULL;
        CGContextRef c = canvas(width, height);
        if (!c) return NULL;
        CGRect wanted = CGRectMake(x, y, width, height);
        int seen = 0;
        SCShareableContent *all = shareable();
        NSMutableArray *own = [NSMutableArray array]; /* Lumen's own frame, cursor and banner are never in the picture */
        for (SCWindow *w in all.windows)
            if (w.owningApplication.processID == getpid()) [own addObject:w];
        for (SCDisplay *d in all.displays) {
            CGRect part = CGRectIntersection(wanted, d.frame);
            if (CGRectIsNull(part) || part.size.width < 1 || part.size.height < 1) continue;
            SCContentFilter *filter = [[SCContentFilter alloc] initWithDisplay:d excludingWindows:own];
            SCStreamConfiguration *how = plain(part.size.width, part.size.height);
            how.sourceRect = CGRectOffset(part, -d.frame.origin.x, -d.frame.origin.y);
            CGImageRef image = picture(filter, how);
            if (!image) continue;
            CGContextDrawImage(c, CGRectMake(part.origin.x - x, height - (part.origin.y - y) - part.size.height, part.size.width, part.size.height), image);
            CGImageRelease(image);
            seen = 1;
        }
        if (seen) return pixels(c);
        CGContextRelease(c);
        return NULL;
    }
}

/* One window's own picture, whatever covers it. width and height are filled in. */
OUT unsigned char *lumen_look_at(unsigned wid, int *width, int *height) {
    @autoreleasepool {
        if (!CGPreflightScreenCaptureAccess()) return NULL;
        for (SCWindow *w in shareable().windows) {
            if (w.windowID != wid) continue;
            size_t wide = MAX(1, (size_t)w.frame.size.width), high = MAX(1, (size_t)w.frame.size.height);
            SCStreamConfiguration *how = plain(wide, high);
            how.ignoreShadowsSingleWindow = YES;
            CGImageRef image = picture([[SCContentFilter alloc] initWithDesktopIndependentWindow:w], how);
            if (!image) return NULL;
            CGContextRef c = canvas(wide, high);
            CGContextSetRGBFillColor(c, 1, 1, 1, 1);
            CGContextFillRect(c, CGRectMake(0, 0, wide, high));
            CGContextDrawImage(c, CGRectMake(0, 0, wide, high), image);
            CGImageRelease(image);
            *width = (int)wide;
            *height = (int)high;
            return pixels(c);
        }
        return NULL;
    }
}

/* All screens together: x, y, width, height. */
OUT void lumen_screen(double *out) {
    CGDirectDisplayID ids[16];
    uint32_t count = 0;
    CGRect all = CGRectNull;
    CGGetActiveDisplayList(16, ids, &count);
    for (uint32_t i = 0; i < count; i++) all = CGRectUnion(all, CGDisplayBounds(ids[i]));
    out[0] = all.origin.x, out[1] = all.origin.y, out[2] = all.size.width, out[3] = all.size.height;
}

/* --- mouse and keys ------------------------------------------------------------------------------------------------------ */

static CGEventFlags held = 0; /* the modifier keys Lumen is holding down */

static void give(CGEventRef e, int pid) {
    if (!e) return;
    if (pid > 0) CGEventPostToPid(pid, e);
    else CGEventPost(kCGHIDEventTap, e);
    CFRelease(e);
}

OUT void lumen_pointer(double *out) {
    CGEventRef e = CGEventCreate(NULL);
    CGPoint at = CGEventGetLocation(e);
    CFRelease(e);
    out[0] = at.x, out[1] = at.y;
}

/* kind 0: move, 1: down, 2: up; button 0 left, 1 right, 2 middle; click: the first, second ... of a double click. pid 0: the real
   mouse; else only that program is told, in its window wid. dx, dy: how far a move is (a game's camera reads that). */
OUT void lumen_mouse(int kind, double x, double y, int button, int click, double dx, double dy, int pid, unsigned wid) {
    static const CGEventType types[3][3] = {{kCGEventMouseMoved, kCGEventMouseMoved, kCGEventMouseMoved},
                                            {kCGEventLeftMouseDown, kCGEventRightMouseDown, kCGEventOtherMouseDown},
                                            {kCGEventLeftMouseUp, kCGEventRightMouseUp, kCGEventOtherMouseUp}};
    CGEventRef e = CGEventCreateMouseEvent(NULL, types[kind][button], CGPointMake(x, y), (CGMouseButton)button);
    if (!e) return;
    CGEventSetIntegerValueField(e, kCGMouseEventClickState, click);
    if (kind == 0) {
        CGEventSetIntegerValueField(e, kCGMouseEventDeltaX, (int64_t)dx);
        CGEventSetIntegerValueField(e, kCGMouseEventDeltaY, (int64_t)dy);
    }
    if (wid) {
        CGEventSetIntegerValueField(e, kCGMouseEventWindowUnderMousePointer, wid);
        CGEventSetIntegerValueField(e, kCGMouseEventWindowUnderMousePointerThatCanHandleThisEvent, wid);
    }
    CGEventSetFlags(e, held);
    give(e, pid);
}

OUT void lumen_key(int code, int down, int pid) {
    CGEventFlags own = 0;
    switch (code) {
        case kVK_Command: own = kCGEventFlagMaskCommand; break;
        case kVK_Shift: own = kCGEventFlagMaskShift; break;
        case kVK_Option: own = kCGEventFlagMaskAlternate; break;
        case kVK_Control: own = kCGEventFlagMaskControl; break;
    }
    if (own) held = down ? held | own : held & ~own;
    CGEventRef e = CGEventCreateKeyboardEvent(NULL, (CGKeyCode)code, down != 0);
    if (!e) return;
    CGEventFlags extra = (code >= kVK_Home && code <= kVK_UpArrow) || (code >= kVK_F5 && code <= kVK_F12) ? kCGEventFlagMaskSecondaryFn : 0;
    CGEventSetFlags(e, held | extra);
    give(e, pid);
}

/* One letter, whatever the keyboard has on its keys and whichever input method is on. */
OUT void lumen_letter(const char *utf8, int pid) {
    @autoreleasepool {
        NSString *s = [NSString stringWithUTF8String:utf8];
        UniChar units[32];
        NSUInteger n = MIN(s.length, (NSUInteger)32);
        [s getCharacters:units range:NSMakeRange(0, n)];
        for (int down = 1; down >= 0; down--) {
            CGEventRef e = CGEventCreateKeyboardEvent(NULL, 0, down);
            if (!e) return;
            CGEventSetFlags(e, 0);
            CGEventKeyboardSetUnicodeString(e, n, units);
            give(e, pid);
        }
    }
}

static void letters(int *codes) {
    for (int i = 0; i < 128; i++) codes[i] = -1;
    TISInputSourceRef source = TISCopyCurrentASCIICapableKeyboardLayoutInputSource();
    CFDataRef data = source ? TISGetInputSourceProperty(source, kTISPropertyUnicodeKeyLayoutData) : NULL;
    if (data) {
        const UCKeyboardLayout *layout = (const UCKeyboardLayout *)CFDataGetBytePtr(data);
        for (int code = 0; code < 128; code++) {
            UInt32 dead = 0;
            UniChar got[4];
            UniCharCount n = 0;
            if (code == kVK_ANSI_KeypadEquals || (code >= kVK_ANSI_KeypadDecimal && code <= kVK_ANSI_Keypad9)) continue;
            if (UCKeyTranslate(layout, code, kUCKeyActionDown, 0, LMGetKbdType(), kUCKeyTranslateNoDeadKeysMask, &dead, 4, &n, got) == noErr && n == 1 && got[0] < 128 &&
                codes[got[0]] < 0)
                codes[got[0]] = code;
        }
    }
    if (source) CFRelease(source);
}

/* Which key types this letter on the user's keyboard (128 letters, -1: none). The system tells only the window's thread; from
   another one it is asked there, for a second at most. */
OUT void lumen_keyboard(int *codes) {
    if (NSThread.isMainThread) {
        letters(codes);
        return;
    }
    int *found = calloc(128, sizeof(int)); /* kept when nobody answers in time: it may still be written to */
    dispatch_semaphore_t ready = dispatch_semaphore_create(0);
    dispatch_async(dispatch_get_main_queue(), ^{
        letters(found);
        dispatch_semaphore_signal(ready);
    });
    int late = dispatch_semaphore_wait(ready, dispatch_time(DISPATCH_TIME_NOW, NSEC_PER_SEC)) != 0;
    for (int i = 0; i < 128; i++) codes[i] = late ? -1 : found[i];
    if (!late) free(found);
}

/* --- the keys that stop it ------------------------------------------------------------------------------------------------ */

static void (*stopped)(void);

static OSStatus stop_pressed(EventHandlerCallRef next, EventRef event, void *data) {
    if (stopped) stopped();
    return noErr;
}

/* Control, Option and Escape together, in whatever program the user is. */
OUT void lumen_stop_keys(void (*pressed)(void)) {
    stopped = pressed;
    on_main(^{
        static EventHotKeyRef key;
        if (key) return;
        EventTypeSpec kind = {kEventClassKeyboard, kEventHotKeyPressed};
        InstallApplicationEventHandler(&stop_pressed, 1, &kind, NULL, NULL);
        EventHotKeyID name = {'LUMN', 1};
        RegisterEventHotKey(kVK_Escape, controlKey | optionKey, name, GetApplicationEventTarget(), 0, &key);
    });
}

/* --- programs ------------------------------------------------------------------------------------------------------------- */

/* The app the system knows by this name of its own (com.apple.TextEdit), as its .app folder. NULL: there is none. */
OUT char *lumen_find_app(const char *identifier) {
    @autoreleasepool {
        NSURL *url = [NSWorkspace.sharedWorkspace URLForApplicationWithBundleIdentifier:@(identifier)];
        return url ? text(url.path) : NULL;
    }
}

/* Start an app (a .app folder) with words of its own; behind the others when quiet. Its process id, 0 when it did not start. */
OUT int lumen_open_app(const char *path, const char *args_json, int quiet) {
    @autoreleasepool {
        NSWorkspaceOpenConfiguration *how = [NSWorkspaceOpenConfiguration configuration];
        how.createsNewApplicationInstance = YES;
        how.activates = !quiet;
        how.addsToRecentItems = NO;
        NSArray *args = [NSJSONSerialization JSONObjectWithData:[NSData dataWithBytes:args_json length:strlen(args_json)] options:0 error:nil];
        if ([args isKindOfClass:NSArray.class]) how.arguments = args;
        __block int pid = 0;
        dispatch_semaphore_t ready = dispatch_semaphore_create(0);
        [NSWorkspace.sharedWorkspace openApplicationAtURL:[NSURL fileURLWithPath:@(path)] configuration:how completionHandler:^(NSRunningApplication *app, NSError *e) {
            pid = app.processIdentifier;
            dispatch_semaphore_signal(ready);
        }];
        dispatch_semaphore_wait(ready, dispatch_time(DISPATCH_TIME_NOW, 30 * NSEC_PER_SEC));
        return pid;
    }
}

OUT int lumen_quit_app(int pid, int force) {
    NSRunningApplication *app = [NSRunningApplication runningApplicationWithProcessIdentifier:pid];
    return app ? (force ? [app forceTerminate] : [app terminate]) : 0;
}

/* --- a tool's window over Lumen's ----------------------------------------------------------------------------------------- */

static NSWindow *window_from(void *view) { return ((__bridge NSView *)view).window; }

OUT long lumen_window_number(void *view) { return window_from(view).windowNumber; }

/* Lumen, which started this tool, becomes the program in use: a click in the tool is a click in Lumen's window. */
static void bring_lumen(void) {
    NSRunningApplication *lumen = [NSRunningApplication runningApplicationWithProcessIdentifier:getppid()];
    if (!lumen || lumen.isActive || NSApp.isActive) return;
    if ([lumen.bundleURL.pathExtension isEqualToString:@"app"]) {
        NSWorkspaceOpenConfiguration *how = [NSWorkspaceOpenConfiguration configuration];
        how.activates = YES;
        how.addsToRecentItems = NO;
        [NSWorkspace.sharedWorkspace openApplicationAtURL:lumen.bundleURL configuration:how completionHandler:nil];
    } else {
        [lumen activateWithOptions:0];
    }
}

/* In the tool's program: no icon in the Dock and no menu bar of its own; its window takes clicks and the keyboard without Lumen
   ceasing to be the program the user is in. */
OUT long lumen_tool_window(void *view) {
    NSWindow *w = window_from(view);
    [NSApp setActivationPolicy:NSApplicationActivationPolicyAccessory];
    w.hasShadow = NO;
    w.movable = NO;
    w.hidesOnDeactivate = NO;
    w.animationBehavior = NSWindowAnimationBehaviorNone;
    w.excludedFromWindowsMenu = YES;
    w.collectionBehavior = NSWindowCollectionBehaviorMoveToActiveSpace | NSWindowCollectionBehaviorTransient | NSWindowCollectionBehaviorIgnoresCycle |
                           NSWindowCollectionBehaviorFullScreenAuxiliary;
    if ([w isKindOfClass:NSPanel.class]) {
        w.styleMask |= NSWindowStyleMaskNonactivatingPanel;
        ((NSPanel *)w).becomesKeyOnlyIfNeeded = NO;
        SEL prevents = NSSelectorFromString(@"_setPreventsActivation:"); /* the style alone counts only when the window is made with it */
        if ([w respondsToSelector:prevents]) ((void (*)(id, SEL, BOOL))[w methodForSelector:prevents])(w, prevents, YES);
    }
    [NSEvent addLocalMonitorForEventsMatchingMask:NSEventMaskLeftMouseDown | NSEventMaskRightMouseDown handler:^NSEvent *(NSEvent *e) {
        if (e.window == w && e.CGEvent) bring_lumen(); /* a real click only: what the AI does (lumen_tool_mouse) moves nothing of the user's */
        return e;
    }];
    NSApp.mainMenu = [NSMenu new]; /* Lumen's stays at the top of the screen; what its keys do is Lumen's too */
    [NSEvent addLocalMonitorForEventsMatchingMask:NSEventMaskKeyDown handler:^NSEvent *(NSEvent *e) {
        NSEventModifierFlags with = e.modifierFlags & (NSEventModifierFlagCommand | NSEventModifierFlagOption | NSEventModifierFlagControl | NSEventModifierFlagShift);
        NSString *key = e.charactersIgnoringModifiers.lowercaseString;
        if (with != NSEventModifierFlagCommand || !e.CGEvent) return e;
        NSRunningApplication *lumen = [NSRunningApplication runningApplicationWithProcessIdentifier:getppid()];
        if ([key isEqualToString:@"q"]) [lumen terminate];
        else if ([key isEqualToString:@"h"]) [lumen hide];
        else if ([key isEqualToString:@"m"]) dprintf(STDOUT_FILENO, "LUMEN_KEY=m\n");
        else return e;
        return nil;
    }];
    return w.windowNumber;
}

/* Lumen says on the tool's standard input where the window belongs: "P x y width height above front show". It is put there on the
   window's own thread, without waiting for Python. Every other line goes to `other`. */
OUT void lumen_tool_follow(void *view, void (*other)(const char *line), void (*over)(void)) {
    NSWindow *w = window_from(view);
    NSFileHandle *in = NSFileHandle.fileHandleWithStandardInput;
    NSMutableData *rest = [NSMutableData data];
    in.readabilityHandler = ^(NSFileHandle *h) {
        NSData *more = h.availableData;
        if (!more.length) {
            h.readabilityHandler = nil;
            dispatch_async(dispatch_get_main_queue(), ^{ if (over) over(); });
            return;
        }
        [rest appendData:more];
        NSMutableArray<NSString *> *lines = [NSMutableArray array];
        const char *bytes = rest.bytes;
        NSUInteger start = 0;
        for (NSUInteger i = 0; i < rest.length; i++)
            if (bytes[i] == '\n') {
                NSString *line = [[NSString alloc] initWithBytes:bytes + start length:i - start encoding:NSUTF8StringEncoding];
                if (line) [lines addObject:line];
                start = i + 1;
            }
        [rest replaceBytesInRange:NSMakeRange(0, start) withBytes:NULL length:0];
        NSString *place = nil;
        for (NSString *line in lines) {
            if ([line hasPrefix:@"P "]) place = line; /* only the newest place counts */
            else dispatch_async(dispatch_get_main_queue(), ^{ if (other) other(line.UTF8String); });
        }
        if (!place) return;
        dispatch_async(dispatch_get_main_queue(), ^{
            double x, y, width, height;
            long above;
            int front, show;
            if (sscanf(place.UTF8String, "P %lf %lf %lf %lf %ld %d %d", &x, &y, &width, &height, &above, &front, &show) != 7) return;
            if (!show) {
                [w orderOut:nil];
                return;
            }
            double base = CGDisplayBounds(CGMainDisplayID()).size.height;
            NSRect frame = NSMakeRect(x, base - y - height, width, height);
            if (!NSEqualRects(w.frame, frame)) [w setFrame:frame display:YES];
            NSInteger level = front ? NSNormalWindowLevel + 1 : NSNormalWindowLevel;
            if (w.level != level) w.level = level;
            [w orderWindow:NSWindowAbove relativeTo:front ? 0 : above];
        });
    };
}

/* 1: the first window lies before the second (numbers of the window server). */
OUT int lumen_is_before(long one, long other) {
    CFArrayRef all = CGWindowListCreate(kCGWindowListOptionOnScreenOnly, kCGNullWindowID);
    int before = 1;
    for (CFIndex i = 0; all && i < CFArrayGetCount(all); i++) {
        long number = (long)(uintptr_t)CFArrayGetValueAtIndex(all, i);
        if (number == one) break;
        if (number == other) {
            before = 0;
            break;
        }
    }
    if (all) CFRelease(all);
    return before;
}

/* Of Lumen's window: 1 on the desktop now in front of the user, 2 put away or hidden, 4 its program is the one the user is in. */
OUT int lumen_window_state(void *view) {
    NSWindow *w = window_from(view);
    return (w.isOnActiveSpace ? 1 : 0) | (w.isMiniaturized || !w.isVisible || NSApp.isHidden ? 2 : 0) | (NSApp.isActive ? 4 : 0);
}

/* The strip at the top of Lumen's window in the colour of its page, and the system's own parts of it light or dark. */
OUT void lumen_window_paper(void *view, double red, double green, double blue, int dark) {
    NSWindow *w = window_from(view);
    w.titlebarAppearsTransparent = YES;
    w.backgroundColor = [NSColor colorWithSRGBRed:red green:green blue:blue alpha:1];
    w.appearance = [NSAppearance appearanceNamed:dark ? NSAppearanceNameDarkAqua : NSAppearanceNameAqua];
}

/* Lumen's own 窗口 menu does what a Mac expects of it: the list of windows and the tiling. 进入全屏幕 stands in 显示 already, so
   the Mac adds none. 帮助 is left as it is: as the Mac's help menu it would take ⌘? away from the feature book. */
OUT void lumen_menu_bar(const char *window) {
    [NSUserDefaults.standardUserDefaults registerDefaults:@{@"NSFullScreenMenuItemEverywhere": @NO}];
    for (NSMenuItem *item in NSApp.mainMenu.itemArray)
        if ([item.title isEqualToString:@(window)]) NSApp.windowsMenu = item.submenu;
}

/* The rest of the menu under the program's name, in the window's language: Qt reads its words only once. */
OUT void lumen_app_menu(const char *services, const char *hide, const char *others, const char *all, const char *quit) {
    for (NSMenuItem *item in NSApp.mainMenu.itemArray.firstObject.submenu.itemArray) {
        if (item.submenu && item.submenu == NSApp.servicesMenu) item.title = @(services);
        else if (item.action == @selector(hide:)) item.title = @(hide);
        else if (item.action == @selector(hideOtherApplications:)) item.title = @(others);
        else if (item.action == @selector(unhideAllApplications:)) item.title = @(all);
        else if (item.action == @selector(terminate:)) item.title = @(quit);
    }
}

/* ⌘?, the key of an app's help: the Mac keeps it for a help menu of its own kind, and with a Chinese keyboard it is ⌘？. So it is
   taken before either of them sees it. */
static void (*helped)(void);
OUT void lumen_help_key(void (*pressed)(void)) {
    static id monitor;
    helped = pressed;
    if (monitor) return;
    monitor = [NSEvent addLocalMonitorForEventsMatchingMask:NSEventMaskKeyDown handler:^NSEvent *(NSEvent *e) {
        NSEventModifierFlags with = e.modifierFlags & (NSEventModifierFlagCommand | NSEventModifierFlagOption | NSEventModifierFlagControl | NSEventModifierFlagShift);
        BOOL mark = [e.charactersIgnoringModifiers isEqualToString:@"?"] || [e.charactersIgnoringModifiers isEqualToString:@"？"];
        if (!helped || !mark || (with & ~NSEventModifierFlagShift) != NSEventModifierFlagCommand) return e;
        helped();
        return nil;
    }];
}

/* What was copied in Lumen stays on the clipboard when Lumen ends: until then it was only promised to it. 1: kept; 0: what is
   there is not Lumen's. */
OUT int lumen_keep_clipboard(void) {
    PasteboardRef mine;
    if (PasteboardCreate(kPasteboardClipboard, &mine) != noErr) return 0;
    PasteboardSyncFlags is = PasteboardSynchronize(mine);
    CFRelease(mine);
    if (!(is & kPasteboardClientIsOwner)) return 0;
    NSPasteboard *board = NSPasteboard.generalPasteboard;
    NSMutableArray *kept = [NSMutableArray new];
    for (NSPasteboardItem *item in board.pasteboardItems) {
        NSPasteboardItem *real = [NSPasteboardItem new];
        for (NSPasteboardType type in item.types) {
            NSData *data = [item dataForType:type];
            if (data) [real setData:data forType:type];
        }
        if (real.types.count) [kept addObject:real];
    }
    if (!kept.count) return 0;
    [board clearContents];
    return [board writeObjects:kept] ? 1 : 0;
}

/* 关于 Lumen: the system's own window, with the app's icon and version. */
OUT void lumen_about(void) { [NSApp orderFrontStandardAboutPanel:nil]; }

/* A window of Lumen's before the tool's (which lies one level up while Lumen is in use), or as every window again. */
OUT void lumen_window_level(void *view, int level) {
    NSWindow *w = window_from(view);
    if (w.level != level) w.level = level;
}

/* A click in a tool's window without the mouse: the event a real one would bring. kind: 0 move, 1 down, 2 up; button as above.
   x, y: from the window's top left corner. On the window's thread. */
OUT void lumen_tool_mouse(void *view, int kind, double x, double y, int button, int click) {
    static const NSEventType types[3][3] = {{NSEventTypeMouseMoved, NSEventTypeMouseMoved, NSEventTypeMouseMoved},
                                            {NSEventTypeLeftMouseDown, NSEventTypeRightMouseDown, NSEventTypeOtherMouseDown},
                                            {NSEventTypeLeftMouseUp, NSEventTypeRightMouseUp, NSEventTypeOtherMouseUp}};
    NSWindow *w = window_from(view);
    NSEvent *e = [NSEvent mouseEventWithType:types[kind][button] location:NSMakePoint(x, w.contentView.frame.size.height - y) modifierFlags:0
                                   timestamp:NSProcessInfo.processInfo.systemUptime windowNumber:w.windowNumber context:nil eventNumber:0 clickCount:click pressure:kind == 1];
    [w sendEvent:e];
}

/* --- notifications --------------------------------------------------------------------------------------------------------- */

static void (*clicked)(const char *name);

@interface LumenNotes : NSObject <UNUserNotificationCenterDelegate>
@end

@implementation LumenNotes
- (void)userNotificationCenter:(UNUserNotificationCenter *)center didReceiveNotificationResponse:(UNNotificationResponse *)response withCompletionHandler:(void (^)(void))done {
    NSString *name = response.notification.request.identifier;
    on_main(^{ if (clicked) clicked(name.UTF8String); });
    done();
}
- (void)userNotificationCenter:(UNUserNotificationCenter *)center willPresentNotification:(UNNotification *)note withCompletionHandler:(void (^)(UNNotificationPresentationOptions))done {
    done(UNNotificationPresentationOptionBanner | UNNotificationPresentationOptionList | UNNotificationPresentationOptionSound);
}
@end

/* A notification of the Mac's own kind, from Lumen; a click gives its name back. 0 where it cannot be (Lumen run from its code, not
   as an app). The system asks the user the first time. */
OUT int lumen_notify(const char *name, const char *title, const char *body, void (*on_click)(const char *name)) {
    @autoreleasepool {
        if (![NSBundle.mainBundle.bundlePath hasSuffix:@".app"] || !NSBundle.mainBundle.bundleIdentifier) return 0;
        static LumenNotes *notes;
        clicked = on_click;
        UNUserNotificationCenter *center = UNUserNotificationCenter.currentNotificationCenter;
        if (!notes) center.delegate = notes = [LumenNotes new];
        UNMutableNotificationContent *what = [UNMutableNotificationContent new];
        what.title = @(title);
        what.body = @(body);
        what.sound = UNNotificationSound.defaultSound;
        UNNotificationRequest *request = [UNNotificationRequest requestWithIdentifier:@(name) content:what trigger:nil];
        [center requestAuthorizationWithOptions:UNAuthorizationOptionAlert | UNAuthorizationOptionSound | UNAuthorizationOptionBadge completionHandler:^(BOOL yes, NSError *e) {
            if (yes) [center addNotificationRequest:request withCompletionHandler:nil];
        }];
        return 1;
    }
}

/* --- the microphone --------------------------------------------------------------------------------------------------------- */

static AVAudioEngine *engine;

/* 1: allowed; 0: the user said no; -1: there is no microphone. The system's own window asks the first time, and this waits for it. */
OUT int lumen_may_hear(int ask) {
    if (![AVCaptureDevice defaultDeviceWithMediaType:AVMediaTypeAudio]) return -1;
    AVAuthorizationStatus now = [AVCaptureDevice authorizationStatusForMediaType:AVMediaTypeAudio];
    if (now != AVAuthorizationStatusNotDetermined || !ask) return now == AVAuthorizationStatusAuthorized || now == AVAuthorizationStatusNotDetermined;
    __block int said = 0;
    dispatch_semaphore_t ready = dispatch_semaphore_create(0);
    [AVCaptureDevice requestAccessForMediaType:AVMediaTypeAudio completionHandler:^(BOOL yes) {
        said = yes;
        dispatch_semaphore_signal(ready);
    }];
    dispatch_semaphore_wait(ready, dispatch_time(DISPATCH_TIME_NOW, 120 * NSEC_PER_SEC));
    return said;
}

/* 16 kHz, one channel, 16 bits: `heard` gets them about twenty times a second, on a thread of its own. */
OUT int lumen_hear(void (*heard)(const short *samples, int count)) {
    @try {
        engine = [AVAudioEngine new];
        AVAudioInputNode *in = engine.inputNode;
        AVAudioFormat *from = [in outputFormatForBus:0];
        AVAudioFormat *to = [[AVAudioFormat alloc] initWithCommonFormat:AVAudioPCMFormatInt16 sampleRate:16000 channels:1 interleaved:YES];
        if (from.sampleRate <= 0 || from.channelCount < 1) return 0;
        AVAudioConverter *turn = [[AVAudioConverter alloc] initFromFormat:from toFormat:to];
        [in installTapOnBus:0 bufferSize:(AVAudioFrameCount)(from.sampleRate / 20) format:from block:^(AVAudioPCMBuffer *got, AVAudioTime *when) {
            AVAudioFrameCount room = (AVAudioFrameCount)(got.frameLength * 16000.0 / from.sampleRate) + 32;
            AVAudioPCMBuffer *out = [[AVAudioPCMBuffer alloc] initWithPCMFormat:to frameCapacity:room];
            __block BOOL given = NO;
            [turn convertToBuffer:out error:nil withInputFromBlock:^AVAudioBuffer *(AVAudioPacketCount n, AVAudioConverterInputStatus *status) {
                *status = given ? AVAudioConverterInputStatus_NoDataNow : AVAudioConverterInputStatus_HaveData;
                AVAudioPCMBuffer *one = given ? nil : got;
                given = YES;
                return one;
            }];
            if (out.frameLength) heard(out.int16ChannelData[0], (int)out.frameLength);
        }];
        [engine prepare];
        return [engine startAndReturnError:nil] ? 1 : 0;
    } @catch (NSException *e) {
        return 0;
    }
}

OUT void lumen_hear_no_more(void) {
    [engine.inputNode removeTapOnBus:0];
    [engine stop];
    engine = nil;
}

/* What was said, written down by the Mac itself, on this computer only. status: 1 good, 0 nothing understood, -1 the user does not
   allow it, -2 this language is not on the Mac (System Settings, Keyboard, Dictation brings it). */
OUT char *lumen_write_down(const char *wav, const char *language, int *status) {
    @autoreleasepool {
        __block SFSpeechRecognizerAuthorizationStatus may = SFSpeechRecognizer.authorizationStatus;
        dispatch_semaphore_t ready = dispatch_semaphore_create(0);
        if (may == SFSpeechRecognizerAuthorizationStatusNotDetermined) {
            [SFSpeechRecognizer requestAuthorization:^(SFSpeechRecognizerAuthorizationStatus s) {
                may = s;
                dispatch_semaphore_signal(ready);
            }];
            dispatch_semaphore_wait(ready, dispatch_time(DISPATCH_TIME_NOW, 120 * NSEC_PER_SEC));
        }
        *status = -1;
        if (may != SFSpeechRecognizerAuthorizationStatusAuthorized) return text(@"");
        SFSpeechRecognizer *who = [[SFSpeechRecognizer alloc] initWithLocale:[NSLocale localeWithLocaleIdentifier:@(language)]];
        *status = -2;
        if (!who || !who.supportsOnDeviceRecognition) return text(@"");
        who.queue = [NSOperationQueue new];
        SFSpeechURLRecognitionRequest *what = [[SFSpeechURLRecognitionRequest alloc] initWithURL:[NSURL fileURLWithPath:@(wav)]];
        what.requiresOnDeviceRecognition = YES;
        what.shouldReportPartialResults = NO;
        what.addsPunctuation = YES;
        __block NSString *said = @"";
        __block BOOL over = NO;
        SFSpeechRecognitionTask *task = [who recognitionTaskWithRequest:what resultHandler:^(SFSpeechRecognitionResult *r, NSError *e) {
            if (r) said = r.bestTranscription.formattedString;
            if ((e || r.isFinal) && !over) {
                over = YES;
                dispatch_semaphore_signal(ready);
            }
        }];
        if (dispatch_semaphore_wait(ready, dispatch_time(DISPATCH_TIME_NOW, 90 * NSEC_PER_SEC)) != 0) [task cancel];
        *status = said.length ? 1 : 0;
        return text(said);
    }
}

/* --- the words on a scanned page ------------------------------------------------------------------------------------------- */

/* The Mac's own reader, on this computer only. Its framework is looked up when somebody reads a scan, not when Lumen starts. */
static VNRecognizeTextRequest *reader(void) {
    static dispatch_once_t once;
    dispatch_once(&once, ^{ dlopen("/System/Library/Frameworks/Vision.framework/Vision", RTLD_LAZY); });
    VNRecognizeTextRequest *r = [NSClassFromString(@"VNRecognizeTextRequest") new];
    r.recognitionLevel = VNRequestTextRecognitionLevelAccurate;
    r.usesLanguageCorrection = YES;
    return r;
}

/* The languages it reads: ["en-US", "zh-Hans", ...]. */
OUT char *lumen_read_languages(void) {
    @autoreleasepool { return json([reader() supportedRecognitionLanguagesAndReturnError:nil] ?: @[]); }
}

/* The lines of a PDF's page (0: the first), as it is seen: [[text, left, top, right, bottom], ...], places as parts of the page.
   languages: "zh-Hans,en-US", the likeliest first. NULL: this page could not be read. */
OUT char *lumen_read_page(const char *pdf, int number, const char *languages) {
    @autoreleasepool {
        CGPDFDocumentRef document = CGPDFDocumentCreateWithURL((__bridge CFURLRef)[NSURL fileURLWithPath:@(pdf)]);
        CGPDFPageRef page = document ? CGPDFDocumentGetPage(document, number + 1) : NULL;
        CGRect box = page ? CGPDFPageGetBoxRect(page, kCGPDFCropBox) : CGRectZero;
        BOOL lying = page && CGPDFPageGetRotationAngle(page) % 180 != 0;
        CGFloat w = lying ? box.size.height : box.size.width, h = lying ? box.size.width : box.size.height;
        CGFloat k = w > 0 && h > 0 ? MIN(300 / 72.0, 6000 / MAX(w, h)) : 0;
        CGContextRef c = k > 0 ? canvas(MAX(1, w * k), MAX(1, h * k)) : NULL;
        if (!c) {
            CGPDFDocumentRelease(document);
            return NULL;
        }
        CGContextSetGrayFillColor(c, 1, 1);
        CGContextFillRect(c, CGRectMake(0, 0, w * k, h * k));
        CGContextScaleCTM(c, k, k);
        CGContextConcatCTM(c, CGPDFPageGetDrawingTransform(page, kCGPDFCropBox, CGRectMake(0, 0, w, h), 0, true));
        CGContextDrawPDFPage(c, page);
        CGImageRef image = CGBitmapContextCreateImage(c);
        CGContextRelease(c);
        CGPDFDocumentRelease(document);
        if (!image) return NULL;
        VNRecognizeTextRequest *r = reader();
        r.recognitionLanguages = [@(languages) componentsSeparatedByString:@","];
        VNImageRequestHandler *handler = [[NSClassFromString(@"VNImageRequestHandler") alloc] initWithCGImage:image options:@{}];
        BOOL good = r && [handler performRequests:@[ r ] error:nil];
        CGImageRelease(image);
        if (!good) return NULL;
        NSMutableArray *lines = [NSMutableArray array];
        for (VNRecognizedTextObservation *o in r.results) {
            CGRect b = o.boundingBox; /* counted from the bottom of the page */
            NSString *words = [o topCandidates:1].firstObject.string;
            if (words.length) [lines addObject:@[ words, @(CGRectGetMinX(b)), @(1 - CGRectGetMaxY(b)), @(CGRectGetMaxX(b)), @(1 - CGRectGetMinY(b)) ]];
        }
        return json(lines);
    }
}
