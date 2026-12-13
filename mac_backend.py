"""macOS 14+ window, capture and input adapters for Meowfishing.

All coordinates passed to the fishing engine are global Quartz points, including
negative origins. ScreenCaptureKit outputs one image pixel per point on Retina
displays so that detector results and pointer locations use the same units.
"""

import ctypes as ct
from ctypes import wintypes as wt
from pathlib import Path
import threading
import time

import AppKit
import HIServices as AX
import numpy as np
import objc
import Quartz as Q
import ScreenCaptureKit as SC


_BUNDLE = "com.roblox.RobloxPlayer"
_local = threading.local()
_screens = ()
_title_height = 28


def set_dock_icon():
    # The bundle provides Finder's icon. Tk runs in the bundled Python process.
    path = Path(__file__).resolve().with_name("Meowfishing.png")
    icon = AppKit.NSImage.alloc().initWithContentsOfFile_(str(path))
    if icon and icon.isValid():
        AppKit.NSApplication.sharedApplication().setApplicationIconImage_(icon)


def check_permissions():
    """Called by the Tk main thread on Start, never on install or import."""
    global _screens, _title_height
    if not AX.AXIsProcessTrustedWithOptions({AX.kAXTrustedCheckOptionPrompt: True}):
        return "Allow Accessibility in Privacy & Security, then reopen the macro."
    if not Q.CGPreflightScreenCaptureAccess():
        Q.CGRequestScreenCaptureAccess()
        return "Allow Screen Recording in Privacy & Security, then reopen the macro."

    # AppKit frames are bottom-up. Record the usable work areas on the main
    # thread so the background fishing worker never calls NSScreen or NSWindow.
    screens = AppKit.NSScreen.screens()
    if not screens:
        return "No display available."
    top = screens[0].frame().size.height

    def rect(frame):
        (x, y), (w, h) = frame
        return tuple(map(round, (x, top-y-h, x+w, top-y)))

    _screens = tuple((rect(s.frame()), rect(s.visibleFrame())) for s in screens)
    frame = AppKit.NSWindow.frameRectForContentRect_styleMask_(
        ((0, 0), (640, 400)), AppKit.NSWindowStyleMaskTitled)
    _title_height = round(frame.size.height - 400)
    return None


def _rect(info):
    r = info[Q.kCGWindowBounds]
    x, y, w, h = (round(r[k]) for k in ("X", "Y", "Width", "Height"))
    return x, y, x+w, y+h


def _is_game_size(info):
    l, t, r, b = _rect(info)
    return info[Q.kCGWindowLayer] == 0 and r-l >= 500 and b-t >= 360


def _window(info):
    return int(info[Q.kCGWindowOwnerPID]), int(info[Q.kCGWindowNumber])


def _visible():
    return Q.CGWindowListCopyWindowInfo(
        Q.kCGWindowListOptionOnScreenOnly | Q.kCGWindowListExcludeDesktopElements,
        Q.kCGNullWindowID) or ()


def roblox_window():
    with objc.autorelease_pool():
        players = AppKit.NSRunningApplication.runningApplicationsWithBundleIdentifier_(_BUNDLE)
        pids = {p.processIdentifier() for p in players}
        choices = [_window(i) for i in _visible()
                   if i[Q.kCGWindowOwnerPID] in pids and _is_game_size(i)]
        current = foreground()
        if current in choices:
            return current
        return choices[0] if len(choices) == 1 else None


def foreground():
    with objc.autorelease_pool():
        app = AppKit.NSWorkspace.sharedWorkspace().frontmostApplication()
        if app is None or app.bundleIdentifier() != _BUNDLE:
            return None
        pid = app.processIdentifier()
        # Pause when a different Roblox window or dialog is in front.
        for info in _visible():
            if info[Q.kCGWindowOwnerPID] == pid and info[Q.kCGWindowLayer] == 0:
                return _window(info)
        return None


def focus(hwnd):
    app = AppKit.NSRunningApplication.runningApplicationWithProcessIdentifier_(hwnd[0])
    if app and app.bundleIdentifier() == _BUNDLE:
        return app.activateWithOptions_(AppKit.NSApplicationActivateIgnoringOtherApps)
    return False


def _info(hwnd):
    windows = Q.CGWindowListCopyWindowInfo(Q.kCGWindowListOptionIncludingWindow, hwnd[1])
    return next((w for w in windows or () if _window(w) == hwnd), None)


def is_window(hwnd):
    with objc.autorelease_pool():
        return _info(hwnd) is not None


def minimized(hwnd):
    with objc.autorelease_pool():
        info = _info(hwnd)
        return not info or not info.get(Q.kCGWindowIsOnscreen, False)


def _fullscreen(rect):
    return any(max(abs(a-b) for a, b in zip(screen, rect)) <= 2
               for screen, _ in _screens)


def bounds(hwnd):
    with objc.autorelease_pool():
        info = _info(hwnd)
        if info is None:
            raise RuntimeError("The Roblox window closed.")
        box = _rect(info)
        l, t, r, b = box
        if not _fullscreen(box):
            t += _title_height
        if r-l < 500 or b-t < 360:
            raise RuntimeError("Make the Roblox window at least 500 × 360.")
        _local.hwnd = hwnd
        return l, t, r, b


def prepare_screen(run):
    """Size only the active game in Advanced mode, once per session."""
    if not run.fullscreen or not run.active():
        return
    with objc.autorelease_pool():
        l, t, r, b = bounds(run.hwnd)
        if abs((r-l)/(b-t)-16/9) < .015:
            return
        work = next((area for (x, y, right, bottom), area in _screens
                     if 2*x <= l+r < 2*right and 2*y <= t+b < 2*bottom), None)
        app = AX.AXUIElementCreateApplication(run.hwnd[0])
        err, window = AX.AXUIElementCopyAttributeValue(app, "AXFocusedWindow", None)
        if err or not window or not work or not run.active():
            run.report("Using current size · Could not adjust the game window")
            return
        err, full = AX.AXUIElementCopyAttributeValue(window, "AXFullScreen", None)
        if not err and full:
            if AX.AXUIElementSetAttributeValue(window, "AXFullScreen", False):
                run.report("Using current size · Could not exit full screen")
                return
            if run.stop.wait(1.2) or not run.active():
                return
        x, y, right, bottom = work
        n = min(120, (right-x)//16, (bottom-y-_title_height)//9)
        if n < 40:
            return
        width, height = 16*n, 9*n+_title_height
        size = AX.AXValueCreate(AX.kAXValueTypeCGSize, (width, height))
        center = ((right+x-width)//2, (bottom+y-height)//2)
        origin = AX.AXValueCreate(AX.kAXValueTypeCGPoint, center)
        AX.AXUIElementSetAttributeValue(window, "AXSize", size)
        if run.active():
            AX.AXUIElementSetAttributeValue(window, "AXPosition", origin)
        if not run.stop.wait(.5) and run.active():
            l, t, r, b = bounds(run.hwnd)
            if abs((r-l)/(b-t)-16/9) > .015:
                run.report("Using current size · Roblox did not accept 16:9")


def _await_result(start):
    done = threading.Event()
    result = []

    def complete(value, error):
        result.append(value)
        done.set()

    start(complete)
    if not done.wait(3) or result[0] is None:
        _local.filter_key = None
        raise RuntimeError("Capture failed · Check Screen Recording access")
    return result[0]


def _filter(hwnd):
    # Reuse the window filter across the meter, cast, reel and collection.
    # Refresh after a move, display change or transient capture failure.
    key = hwnd, bounds(hwnd)
    if (getattr(_local, "filter_key", None) == key
            and time.monotonic() < _local.expires):
        return _local.target
    content = _await_result(lambda callback:
        SC.SCShareableContent.getShareableContentExcludingDesktopWindows_onScreenWindowsOnly_completionHandler_(
            True, True, callback))
    window = next((w for w in content.windows() if w.windowID() == hwnd[1]), None)
    if window is None:
        raise RuntimeError("Roblox is no longer visible.")
    l, t, r, b = key[1]
    for display in content.displays():
        (x, y), (w, h) = display.frame()
        if x <= l and y <= t and r <= x+w and b <= y+h:
            target = SC.SCContentFilter.alloc().initWithDisplay_includingWindows_(display, [window])
            _local.target = target, x, y
            _local.filter_key = key
            _local.expires = time.monotonic()+30
            return _local.target
    raise RuntimeError("Keep the entire game on one display.")


class ScreenCapture:
    def __init__(self, box):
        self.box = box

    def __enter__(self):
        with objc.autorelease_pool():
            hwnd = getattr(_local, "hwnd", None) or foreground()
            if not hwnd or hwnd != foreground():
                raise RuntimeError("Return to Roblox to resume")
            self.target, x, y = _filter(hwnd)
            l, t, r, b = self.box
            self.width, self.height = r-l, b-t
            cfg = self.cfg = SC.SCStreamConfiguration.alloc().init()
            cfg.setSourceRect_(((l-x, t-y), (self.width, self.height)))
            cfg.setWidth_(self.width)
            cfg.setHeight_(self.height)
            cfg.setShowsCursor_(False)
            cfg.setPixelFormat_(0x42475241)  # 32BGRA
            cfg.setColorSpaceName_(Q.kCGColorSpaceSRGB)
        return self

    def __exit__(self, *_):
        self.cfg = self.target = None

    def read(self):
        with objc.autorelease_pool():
            image = _await_result(lambda callback:
                SC.SCScreenshotManager.captureImageWithFilter_configuration_completionHandler_(
                    self.target, self.cfg, callback))
            stride = Q.CGImageGetBytesPerRow(image)
            if (Q.CGImageGetWidth(image) != self.width or Q.CGImageGetHeight(image) != self.height
                    or Q.CGImageGetBitsPerPixel(image) != 32):
                raise RuntimeError("Unexpected game frame size or pixel format")
            data = Q.CGDataProviderCopyData(Q.CGImageGetDataProvider(image))
            rows = np.frombuffer(data, np.uint8, count=stride*self.height).reshape(self.height, stride)
            pixels = rows[:, :self.width*4].reshape(self.height, self.width, 4)
            return pixels[:, :, 2::-1].copy()


def _cursor():
    p = Q.CGEventGetLocation(Q.CGEventCreate(None))
    return round(p.x), round(p.y)


def get_cursor(out):
    with objc.autorelease_pool():
        pos = ct.cast(out, ct.POINTER(wt.POINT)).contents
        pos.x, pos.y = _cursor()
        return True


def _send(event):
    Q.CGEventPost(Q.kCGHIDEventTap, event)


def set_cursor(x, y):
    with objc.autorelease_pool():
        _send(Q.CGEventCreateMouseEvent(None, Q.kCGEventMouseMoved,
                                        (int(x), int(y)), Q.kCGMouseButtonLeft))
    return True


def mouse(flags, dx, dy, data, extra):
    with objc.autorelease_pool():
        if flags == 0x800:
            _send(Q.CGEventCreateScrollWheelEvent(
                None, Q.kCGScrollEventUnitLine, 1, int(data/120)))
            return
        x, y = _cursor()
        right = flags in (8, 16) or (flags == 1 and getattr(_local, "dragging", False))
        button = Q.kCGMouseButtonRight if right else Q.kCGMouseButtonLeft
        kinds = {1: Q.kCGEventRightMouseDragged if right else Q.kCGEventMouseMoved,
                 2: Q.kCGEventLeftMouseDown, 4: Q.kCGEventLeftMouseUp,
                 8: Q.kCGEventRightMouseDown, 16: Q.kCGEventRightMouseUp}
        event = Q.CGEventCreateMouseEvent(None, kinds[flags], (x+dx, y+dy), button)
        if flags == 1:
            Q.CGEventSetIntegerValueField(event, Q.kCGMouseEventDeltaX, dx)
            Q.CGEventSetIntegerValueField(event, Q.kCGMouseEventDeltaY, dy)
        _send(event)
        if flags in (8, 16):
            _local.dragging = flags == 8


# Windows virtual key to macOS hardware key code.
_KEYS = {0x41: 0, 0x53: 1, 0x44: 2, 0x57: 13, 0x45: 14, 0x54: 17,
         0x31: 18, 0x25: 123, 0x27: 124}


def keyboard(key, scan_code, flags, extra):
    with objc.autorelease_pool():
        _send(Q.CGEventCreateKeyboardEvent(None, _KEYS[key], not (flags & 2)))


def listen_hotkeys(app):
    """Observe only F8 and F9. Use the panel if key monitoring isn't available."""
    previous = set()
    while not app.quit_hotkeys.wait(.015):
        with objc.autorelease_pool():
            down = {vk for code, vk in ((100, 0x77), (101, 0x78))
                    if Q.CGEventSourceKeyState(Q.kCGEventSourceStateCombinedSessionState, code)}
        for key in down-previous:
            app.hotkeys.put(key)
        previous = down
