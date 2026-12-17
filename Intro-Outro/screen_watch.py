"""
Keeps every Display Capture on the MAIN monitor (the one at 0,0, where full-screen games run), so
"Any Game (Display Capture)" (+ its "Clean Recording") never shows the wrong screen or goes black.

Why (2026-12-17, God of War): OBS started while Windows was half-way through a screen change (the
2nd monitor, a portrait Gigabyte G24F, was cloned), so the capture was moved to the Gigabyte. Windows
then extended the screens + HDR came on, and the capture stayed on the Gigabyte: black stream/record.

Started hidden by intro_outro_controls.lua when OBS loads it (--obs-pid <OBS pid>), quits with OBS.
Every 3 s it reads the main monitor (user32, no OBS work); only when that changes, or every 30 s,
it checks the Display Capture sources over OBS's WebSocket (one kept connection) and fixes them:
  - monitor_id = the main monitor
  - method: Auto (DXGI, the lightest) if that monitor was connected when OBS started, else WGC
    (OBS's DXGI cannot open a monitor that appeared after OBS started: tested, no picture; WGC can)
force_sdr (Windows' own SDR picture when HDR is on) is not touched. Log: screen_watch.log.

Canvas = the main monitor's size (user 2026-12-17: "whatever quality the PC game runs at must be
recorded, 4K/2K same to same ... not for streaming, Start Recording only"): in a scene collection
WITH a Display Capture (= PC Game; PS5 has none and stays 1080p), the canvas (base + output) is set
to the main monitor's current size (2560x1440 now), at most 3840x2160 (H.264 encoders stop at 4096).
Only while NO output runs (OBS cannot change it during a recording/stream), and only once the size
has been the same for 2 checks (a game switching modes). OBS 33 keeps the layout (relative
positions). Streams stay 1080p: YouTube = profile Rescale Output 1920x1080, Kick = the Lua script.
--once: one check, print what it sees/does, exit (for testing; no --obs-pid needed).
"""
import ctypes, ctypes.wintypes as wt, importlib.util, os, sys, time

HERE = os.path.dirname(os.path.abspath(__file__))
LOG = os.path.join(HERE, "screen_watch.log")
POLL_S, RECHECK_S = 3, 30
METHOD_AUTO, METHOD_WGC = 0, 2
SYNCHRONIZE = 0x00100000
MONITOR_DEFAULTTOPRIMARY = 1
EDD_GET_DEVICE_INTERFACE_NAME = 1
DISPLAY_DEVICE_ACTIVE = 1

MAX_W, MAX_H = 3840, 2160

user32 = ctypes.WinDLL("user32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
try:
    user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))   # real pixels, not Windows' scaled ones
except (AttributeError, OSError):
    pass
kernel32.OpenProcess.restype = wt.HANDLE
user32.MonitorFromPoint.restype = wt.HANDLE
user32.MonitorFromPoint.argtypes = [wt.POINT, wt.DWORD]


class MONITORINFOEXW(ctypes.Structure):
    _fields_ = [("cbSize", wt.DWORD), ("rcMonitor", wt.RECT), ("rcWork", wt.RECT),
                ("dwFlags", wt.DWORD), ("szDevice", wt.WCHAR * 32)]


class DISPLAY_DEVICEW(ctypes.Structure):
    _fields_ = [("cb", wt.DWORD), ("DeviceName", wt.WCHAR * 32), ("DeviceString", wt.WCHAR * 128),
                ("StateFlags", wt.DWORD), ("DeviceID", wt.WCHAR * 128), ("DeviceKey", wt.WCHAR * 128)]


def log(msg):
    try:
        with open(LOG, "a", encoding="utf-8") as f:
            f.write(time.strftime("%Y-%m-%d %H:%M:%S ") + msg + "\n")
        if os.path.getsize(LOG) > 200_000:
            lines = open(LOG, encoding="utf-8").read().splitlines()[-300:]
            open(LOG, "w", encoding="utf-8").write("\n".join(lines) + "\n")
    except OSError:
        pass


def monitor_paths(gdi_name):
    """Windows' monitor ids for one screen (\\\\.\\DISPLAY1), as OBS saves them in monitor_id."""
    out, i = [], 0
    while True:
        dd = DISPLAY_DEVICEW()
        dd.cb = ctypes.sizeof(dd)
        if not user32.EnumDisplayDevicesW(gdi_name, i, ctypes.byref(dd), EDD_GET_DEVICE_INTERFACE_NAME):
            return out
        if dd.StateFlags & DISPLAY_DEVICE_ACTIVE and dd.DeviceID:
            out.append(dd.DeviceID)
        i += 1


def canvas_for(w, h):
    """The canvas for a monitor of w x h: the same, shrunk to fit 3840x2160 if bigger, even numbers."""
    f = min(1.0, MAX_W / w, MAX_H / h)
    return int(w * f) // 2 * 2, int(h * f) // 2 * 2


def screens():
    """(main monitor id or None, set of all connected monitor ids, (width, height) of the main monitor)"""
    main, size = None, None
    h = user32.MonitorFromPoint(wt.POINT(0, 0), MONITOR_DEFAULTTOPRIMARY)
    mi = MONITORINFOEXW()
    mi.cbSize = ctypes.sizeof(mi)
    if h and user32.GetMonitorInfoW(h, ctypes.byref(mi)):
        p = monitor_paths(mi.szDevice)
        main = p[0] if p else None
        r = mi.rcMonitor
        if r.right - r.left > 0 and r.bottom - r.top > 0:
            size = (r.right - r.left, r.bottom - r.top)
    every, i = set(), 0
    while True:
        dd = DISPLAY_DEVICEW()
        dd.cb = ctypes.sizeof(dd)
        if not user32.EnumDisplayDevicesW(None, i, ctypes.byref(dd), 0):
            break
        every.update(monitor_paths(dd.DeviceName))
        i += 1
    return main, every, size


spec = importlib.util.spec_from_file_location("ask_clean_record", os.path.join(HERE, "ask_clean_record.py"))
acr = importlib.util.module_from_spec(spec)
spec.loader.exec_module(acr)          # its OBS class = the WebSocket client


class Watch:
    def __init__(self, verbose=False):
        self.obs = None
        self.verbose = verbose
        self.at_start = screens()[1]    # monitors connected when OBS started (this helper starts with it)

    def call(self, rtype, data=None):
        if self.obs is None:
            self.obs = acr.OBS()
        try:
            return self.obs.call(rtype, data)
        except Exception:
            try:
                self.obs.close()
            except Exception:
                pass
            self.obs = None
            raise

    def fit_canvas(self, size):
        """PC Game canvas = the main monitor's size, only while nothing records or streams."""
        want = canvas_for(*size)
        # only when the profile and the scene collection are the same setup ("PC Game" + "PC Game"): while
        # someone switches setups the two differ for a moment, and the canvas would land in the wrong profile
        # (2026-12-17: the PS5 profile got 2560x1440 that way)
        prof = self.call("GetProfileList").get("currentProfileName")
        coll = self.call("GetSceneCollectionList").get("currentSceneCollectionName")
        if prof != coll:
            if self.verbose:
                print("canvas not changed: profile %r and scene collection %r differ (switching?)" % (prof, coll))
            return
        v = self.call("GetVideoSettings")
        have = (v.get("baseWidth"), v.get("baseHeight"))
        if self.verbose:
            print("canvas %sx%s, output %sx%s, main monitor %dx%d -> wanted %dx%d" % (
                have[0], have[1], v.get("outputWidth"), v.get("outputHeight"), size[0], size[1], want[0], want[1]))
        if have == want and (v.get("outputWidth"), v.get("outputHeight")) == want:
            return
        busy = [o.get("outputName") for o in self.call("GetOutputList").get("outputs", []) if o.get("outputActive")]
        if busy:
            if self.verbose:
                print("not changed: busy (%s)" % ", ".join(busy))
            return
        self.call("SetVideoSettings", {"baseWidth": want[0], "baseHeight": want[1],
                                       "outputWidth": want[0], "outputHeight": want[1]})
        msg = "canvas %sx%s -> %dx%d (main monitor %dx%d): recordings at the game's full size" % (
            have[0], have[1], want[0], want[1], size[0], size[1])
        log(msg)
        if self.verbose:
            print("FIXED " + msg)

    def check(self, main, size=None):
        """Returns True when OBS answered (so the next check can wait). size = main monitor size,
        only passed once it has been steady, else the canvas is left alone this time."""
        if not main:
            return False
        method = METHOD_AUTO if main in self.at_start else METHOD_WGC
        try:
            inputs = self.call("GetInputList", {"inputKind": "monitor_capture"}).get("inputs", [])
            if inputs and size:
                self.fit_canvas(size)
            for it in inputs:
                name = it.get("inputName", "")
                s = self.call("GetInputSettings", {"inputName": name}).get("inputSettings", {})
                cur, cur_m = s.get("monitor_id", ""), int(s.get("method", 0) or 0)
                if self.verbose:
                    print("%s: monitor %s, method %s" % (name, cur, cur_m))
                if cur.lower() == main.lower() and cur_m == method:
                    continue
                self.call("SetInputSettings", {"inputName": name, "overlay": True,
                                               "inputSettings": {"monitor_id": main, "method": method}})
                msg = "'%s' -> main monitor %s, method %s (was %s, method %s)" % (
                    name, main, "WGC" if method == METHOD_WGC else "Auto", cur or "-", cur_m)
                log(msg)
                if self.verbose:
                    print("FIXED " + msg)
            return True
        except Exception as e:
            if self.verbose:
                print("OBS not reachable: %s" % e)
            return False


def main(argv):
    if "--once" in argv:
        m, every, size = screens()
        print("main monitor:", m, size)
        print("connected:", sorted(every))
        Watch(verbose=True).check(m, size)
        return 0
    pid = int(argv[argv.index("--obs-pid") + 1]) if "--obs-pid" in argv else 0
    proc = kernel32.OpenProcess(SYNCHRONIZE, False, pid) if pid else None
    if not proc:
        log("no OBS process to follow, exiting")
        return 1
    kernel32.CreateMutexW.restype = wt.HANDLE
    mutex = kernel32.CreateMutexW(None, False, "Local\\AdvanceOBS_screen_watch_%d" % pid)
    if ctypes.get_last_error() == 183:       # ERROR_ALREADY_EXISTS: a script reload started a 2nd copy
        return 0
    w = Watch()
    log("started (OBS pid %d), monitors now: %d" % (pid, len(w.at_start)))
    last_main, last_ok, last_size, prev_size = None, 0.0, None, None
    while kernel32.WaitForSingleObject(proc, POLL_S * 1000) != 0:     # 0 = OBS has exited
        main_now, _, size_now = screens()
        steady = size_now is not None and size_now == prev_size      # same size 2 checks in a row
        prev_size = size_now
        if (main_now != last_main or time.time() - last_ok > RECHECK_S
                or (steady and size_now != last_size)):
            if main_now != last_main and last_main is not None:
                log("main monitor changed: %s -> %s" % (last_main, main_now))
            if w.check(main_now, size_now if steady else None):
                last_ok = time.time()
                if steady:
                    last_size = size_now
            last_main = main_now
    log("OBS closed, exiting")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
