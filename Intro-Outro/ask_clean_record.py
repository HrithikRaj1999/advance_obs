"""ADVANCE OBS - the two questions OBS asks (started by intro_outro_controls.lua).

1) After Start Streaming: "Also save your gameplay?"
  STREAM + PURE GAMEPLAY (or no answer in 30 s; keys G / Enter) -> the "Clean Recording" filter
        (Source Record plugin) on the game source (Capture Card or Game Capture) starts recording:
        game picture + game sound only, no camera / mic / overlays, into the folder set in the
        filter (e.g. D:\\Clean_Gameplay). It stops by itself with the stream.
  ONLY STREAM (keys S / Esc) -> no gameplay file; the stream is not touched either way.

2) After Start Recording (--record): "What do you want to record?"
  At rest the filter is in mode 3 ("while OBS records"), so the clean file starts together with
  OBS's own recording and no gameplay is lost while the question is open.
  PURE GAMEPLAY (or no answer in 20 s) -> the clean file is the one you keep. OBS's own recording
        (camera + mic) keeps going quietly (OBS never shows "Paused"); at Stop Recording
        auto_intro_outro.lua runs this script with --drop-camera, which deletes that camera copy
        once the clean file is checked to be as long as the recording (flag file in %TEMP%).
        Pause / Resume in OBS pause and resume both files.
  CAMERA + MIC -> OBS's recording (game + cam + mic + overlays) carries on; the clean
        file is switched off for this recording and its first few seconds are deleted.

Talks to OBS through its built-in WebSocket server (Tools -> WebSocket Server Settings),
reading the port and password from OBS's own config. Python standard library only.

  pythonw ask_clean_record.py                  stream question (OBS starts it)
  pythonw ask_clean_record.py --record         recording question (OBS starts it)
  pythonw ask_clean_record.py [--record] --demo        show the window only, change nothing
  --source "Name"   the source that has the "Clean Recording" filter (found by itself if left out)
  settings.json (package folder) "brand": the name shown at the top of the windows.
  python  ask_clean_record.py --record --auto pure|camera   answer by itself after 1 s (testing)
  python  ask_clean_record.py --auto pure|stream            same for the stream question
  python  ask_clean_record.py --check          test the OBS connection, print the filter settings
  pythonw ask_clean_record.py --drop-camera CAMERA.mp4 --clean CLEAN.mp4   (auto_intro_outro.lua, at Stop)
"""
import base64, ctypes, glob, hashlib, json, os, queue, shutil, socket, struct, subprocess, sys, threading, time

SOURCE = ""                  # found by itself (the source with the filter below) or --source
FILTER = "Clean Recording"
RECORD_WHILE_LIVE = 4        # Source Record: "Streaming or Recording"
MODE_OFF, MODE_WITH_RECORDING = 0, 3
GAME_SCENE = "Game"
COUNTDOWN_S = 30
RECORD_COUNTDOWN_S = 20
# tells auto_intro_outro.lua: "pure gameplay - delete OBS's camera copy when recording stops"
PURE_FLAG = os.path.join(os.environ.get("TEMP", "."), "cryptic_pure_gameplay.flag")
SMALL_CLEAN_BYTES = 300 * 1024 * 1024    # only a few-seconds clean file is ever deleted
HERE = os.path.dirname(os.path.abspath(__file__))
LOG = os.path.join(HERE, "ask_clean_record.log")
SETTINGS = os.path.join(os.path.dirname(HERE), "settings.json")   # written by the installer
WS_CONFIG = os.path.join(os.environ.get("APPDATA", ""), "obs-studio", "plugin_config", "obs-websocket", "config.json")


def log(msg):
    try:
        with open(LOG, "a", encoding="utf-8") as f:
            f.write(time.strftime("%Y-%m-%d %H:%M:%S ") + msg + "\n")
    except OSError:
        pass


# ---------------------------------------------------------------- tiny obs-websocket v5 client
class OBS:
    def __init__(self, timeout=6):
        cfg = json.load(open(WS_CONFIG, encoding="utf-8"))
        if not cfg.get("server_enabled"):
            raise RuntimeError("OBS remote control is off (Tools > WebSocket Server Settings)")
        self.port = int(cfg.get("server_port", 4455))
        self.password = cfg.get("server_password", "")
        self.sock = socket.create_connection(("127.0.0.1", self.port), timeout=timeout)
        self.buf = b""
        self.n = 0
        self._handshake()
        hello = self._recv_json()
        ident = {"rpcVersion": 1, "eventSubscriptions": 0}
        auth = hello["d"].get("authentication")
        if auth:
            secret = self._b64sha(self.password + auth["salt"])
            ident["authentication"] = self._b64sha(secret + auth["challenge"])
        self._send_json({"op": 1, "d": ident})
        if self._recv_json().get("op") != 2:
            raise RuntimeError("OBS did not accept the WebSocket password")

    @staticmethod
    def _b64sha(s):
        return base64.b64encode(hashlib.sha256(s.encode("utf-8")).digest()).decode()

    def _handshake(self):
        key = base64.b64encode(os.urandom(16)).decode()
        req = ("GET / HTTP/1.1\r\nHost: 127.0.0.1:%d\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n"
               "Sec-WebSocket-Key: %s\r\nSec-WebSocket-Version: 13\r\n"
               "Sec-WebSocket-Protocol: obswebsocket.json\r\n\r\n") % (self.port, key)
        self.sock.sendall(req.encode())
        while b"\r\n\r\n" not in self.buf:
            chunk = self.sock.recv(4096)
            if not chunk:
                raise RuntimeError("OBS closed the connection")
            self.buf += chunk
        head, self.buf = self.buf.split(b"\r\n\r\n", 1)
        if b" 101 " not in head.split(b"\r\n", 1)[0]:
            raise RuntimeError("OBS refused the WebSocket connection")

    def _send_frame(self, opcode, data):
        mask = os.urandom(4)
        n = len(data)
        hdr = bytearray([0x80 | opcode])
        if n < 126:
            hdr.append(0x80 | n)
        elif n < 65536:
            hdr.append(0x80 | 126); hdr += struct.pack(">H", n)
        else:
            hdr.append(0x80 | 127); hdr += struct.pack(">Q", n)
        self.sock.sendall(bytes(hdr) + mask + bytes(b ^ mask[i % 4] for i, b in enumerate(data)))

    def _send_json(self, obj):
        self._send_frame(0x1, json.dumps(obj).encode("utf-8"))

    def _exact(self, n):
        while len(self.buf) < n:
            chunk = self.sock.recv(65536)
            if not chunk:
                raise RuntimeError("OBS closed the connection")
            self.buf += chunk
        out, self.buf = self.buf[:n], self.buf[n:]
        return out

    def _recv_json(self):
        msg = b""
        while True:
            b0, b1 = self._exact(2)
            op, n = b0 & 0x0F, b1 & 0x7F
            if n == 126:
                n = struct.unpack(">H", self._exact(2))[0]
            elif n == 127:
                n = struct.unpack(">Q", self._exact(8))[0]
            mask = self._exact(4) if b1 & 0x80 else None
            data = self._exact(n)
            if mask:
                data = bytes(b ^ mask[i % 4] for i, b in enumerate(data))
            if op == 0x9:                      # ping
                self._send_frame(0xA, data)
                continue
            if op == 0x8:
                raise RuntimeError("OBS closed the connection")
            msg += data
            if b0 & 0x80 and op in (0x0, 0x1):
                return json.loads(msg.decode("utf-8"))

    def call(self, rtype, data=None):
        self.n += 1
        rid = str(self.n)
        self._send_json({"op": 6, "d": {"requestType": rtype, "requestId": rid, "requestData": data or {}}})
        while True:
            m = self._recv_json()
            if m.get("op") == 7 and m["d"].get("requestId") == rid:
                st = m["d"]["requestStatus"]
                if not st.get("result"):
                    raise RuntimeError("%s failed: %s" % (rtype, st.get("comment") or st.get("code")))
                return m["d"].get("responseData") or {}

    def close(self):
        try:
            self._send_frame(0x8, b"")
            self.sock.close()
        except OSError:
            pass


def brand():
    """Channel name shown at the top of the windows: settings.json -> "brand"."""
    try:
        with open(SETTINGS, encoding="utf-8-sig") as f:
            b = str(json.load(f).get("brand") or "").strip()
        if b:
            return b.upper()
    except (OSError, ValueError):
        pass
    return "ADVANCE OBS"


def ensure_source(obs):
    """Make sure SOURCE names a source that has the Clean Recording filter."""
    global SOURCE
    if SOURCE:
        try:
            obs.call("GetSourceFilter", {"sourceName": SOURCE, "filterName": FILTER})
            return SOURCE
        except RuntimeError:
            log("source %r has no %r filter, searching" % (SOURCE, FILTER))
    names = [i.get("inputName", "") for i in obs.call("GetInputList").get("inputs", [])]
    # or a scene: PC Game's "Game Feed" (Game Capture over Display Capture = the game only, never the desktop)
    names += [sc.get("sceneName", "") for sc in obs.call("GetSceneList").get("scenes", [])]
    for name in names:
        try:
            obs.call("GetSourceFilter", {"sourceName": name, "filterName": FILTER})
        except RuntimeError:
            continue
        SOURCE = name
        return SOURCE
    raise RuntimeError('No source has a "%s" filter (Source Record plugin). Run the installer again.' % FILTER)


def folder_labels():
    """(OBS recording folder, clean gameplay folder) for the window text; generic if OBS can't say."""
    rec, clean = "your OBS recording folder", "your clean gameplay folder"
    try:
        obs = OBS(timeout=2)
    except Exception:
        return rec, clean
    try:
        rec = obs.call("GetRecordDirectory").get("recordDirectory") or rec
        ensure_source(obs)
        clean = obs.call("GetSourceFilter", {"sourceName": SOURCE, "filterName": FILTER}) \
                   .get("filterSettings", {}).get("path") or clean
    except Exception as e:
        log("labels: %s" % e)
    finally:
        obs.close()
    return rec.replace("/", "\\"), clean.replace("/", "\\")


def start_clean_recording():
    """Switch the filter to 'record while live'. Returns (folder, time_started)."""
    t0 = time.time()
    obs = OBS()
    try:
        ensure_source(obs)
        flt = obs.call("GetSourceFilter", {"sourceName": SOURCE, "filterName": FILTER})
        folder = flt.get("filterSettings", {}).get("path", "")
        if not flt.get("filterEnabled", True):
            obs.call("SetSourceFilterEnabled", {"sourceName": SOURCE, "filterName": FILTER, "filterEnabled": True})
        obs.call("SetSourceFilterSettings", {"sourceName": SOURCE, "filterName": FILTER,
                                             "filterSettings": {"record_mode": RECORD_WHILE_LIVE}, "overlay": True})
        live = obs.call("GetStreamStatus").get("outputActive")
    finally:
        obs.close()
    log("YES: clean recording switched on (stream active: %s), folder %s" % (live, folder))
    return folder, t0


def new_file_since(folder, t0):
    if not folder:
        return None
    files = [f for f in glob.glob(os.path.join(folder, "*.mp4")) if os.path.getmtime(f) >= t0 - 2]
    return max(files, key=os.path.getmtime) if files else None


def short(path, n=34):
    """Long folder paths shortened for the window: ...\\last\\two"""
    if len(path) <= n:
        return path
    parts = path.split("\\")
    return "...\\" + "\\".join(parts[-2:]) if len(parts) > 2 else path[-n:]


# ---------------------------------------------------------------- recording question
def size_of(path):
    try:
        return os.path.getsize(path)
    except OSError:
        return -1


def clean_files_created_since(folder, t0):
    if not folder:
        return []
    out = []
    for f in glob.glob(os.path.join(folder, "*_clean.mp4")):
        try:
            if os.path.getctime(f) >= t0:
                out.append(f)
        except OSError:
            pass
    return sorted(out, key=os.path.getctime)


def read_filter(obs):
    ensure_source(obs)
    flt = obs.call("GetSourceFilter", {"sourceName": SOURCE, "filterName": FILTER})
    if not flt.get("filterEnabled", True):
        obs.call("SetSourceFilterEnabled", {"sourceName": SOURCE, "filterName": FILTER, "filterEnabled": True})
    st = flt.get("filterSettings", {})
    return st.get("path", ""), st.get("record_mode")


def set_mode(obs, mode):
    obs.call("SetSourceFilterSettings", {"sourceName": SOURCE, "filterName": FILTER,
                                         "filterSettings": {"record_mode": mode}, "overlay": True})


def unpause_clean(obs):
    r = obs.call("CallVendorRequest", {"vendorName": "source-record", "requestType": "record_unpause",
                                       "requestData": {"source": SOURCE, "filter": FILTER}})
    return r.get("responseData") or {}


def record_pure(t0, progress):
    """OBS is recording (camera + mic). Keep only the clean file. Returns (clean_file, ok).
    OBS's own recording is NOT paused any more: a "Paused" OBS made the user click Resume (2026-12-17), so the
    camera copy keeps recording quietly and is deleted at Stop Recording (auto_intro_outro.lua runs
    --drop-camera, which first checks that the clean file covers the whole recording). OBS's Pause / Resume
    now pause and resume both files together."""
    obs = OBS()
    try:
        rs = obs.call("GetRecordStatus")
        if not rs.get("outputActive"):
            raise RuntimeError("OBS is not recording (was it stopped already?)")
        folder, mode = read_filter(obs)
        if mode not in (MODE_WITH_RECORDING, RECORD_WHILE_LIVE):
            set_mode(obs, MODE_WITH_RECORDING)
        clean = None
        for _ in range(20):                       # the clean file starts with OBS's recording
            files = clean_files_created_since(folder, t0)
            if files:
                clean = files[-1]
                break
            time.sleep(0.5)
        live = obs.call("GetStreamStatus").get("outputActive")
        if not live:                              # no stream to watch the intro: show the game now
            try:
                obs.call("SetCurrentProgramScene", {"sceneName": GAME_SCENE})
            except RuntimeError as e:
                log("could not switch to %s: %s" % (GAME_SCENE, e))
        progress("Keeping only the clean gameplay...")
        ok = False
        if obs.call("GetRecordStatus").get("outputPaused"):
            ok = clean is not None                # paused by you: the clean file is paused with it
        else:
            for attempt in range(3):              # is the clean file being written?
                if clean is None:
                    files = clean_files_created_since(folder, t0)
                    clean = files[-1] if files else None
                a = b = size_of(clean) if clean else -1
                for _ in range(8):                # OBS writes the file in chunks: watch up to 4 s
                    time.sleep(0.5)
                    b = size_of(clean) if clean else -1
                    if clean and b > a >= 0:
                        ok = True
                        break
                log("pure: check %d, clean size %d -> %d" % (attempt + 1, a, b))
                if ok:
                    break
                log("pure: clean file not growing, record_unpause -> %s" % unpause_clean(obs))
        if ok:                                    # tells auto_intro_outro.lua: delete the camera copy at Stop
            with open(PURE_FLAG, "w", encoding="utf-8") as f:
                f.write(time.strftime("%Y-%m-%d %H:%M:%S pure gameplay\n"))
                f.write("clean=%s\n" % os.path.normpath(clean))
    finally:
        obs.close()
    log("PURE GAMEPLAY: camera copy records quietly (deleted at Stop Recording once the clean file is checked), "
        "clean file %s" % clean if ok else
        "PURE GAMEPLAY FAILED: clean file not growing (%s), OBS's camera + mic recording is kept" % clean)
    return clean, ok


def media_seconds(path):
    """Length of a video file in seconds (ffprobe), or None."""
    exe = shutil.which("ffprobe")
    if not exe and shutil.which("ffmpeg"):
        cand = os.path.join(os.path.dirname(shutil.which("ffmpeg")), "ffprobe.exe")
        exe = cand if os.path.isfile(cand) else None
    if not exe:
        return None
    try:
        r = subprocess.run([exe, "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", path],
                           capture_output=True, text=True, timeout=60, creationflags=0x08000000)
        return float(r.stdout.strip())
    except Exception:
        return None


def drop_camera(camera, clean):
    """Stop Recording of a pure gameplay recording (started hidden by auto_intro_outro.lua): delete OBS's camera
    copy, but only when the clean file is there and runs as long as the recording. Never loses gameplay."""
    log("pure stop: camera copy %s, clean file %s" % (camera, clean))
    if not camera or not os.path.isfile(camera):
        log("pure stop: no camera copy to delete")
        return
    if not clean or not os.path.isfile(clean):
        log("pure stop: clean file missing - camera copy KEPT")
        return
    if abs(os.path.getctime(clean) - os.path.getctime(camera)) > 120:     # Windows: creation time
        log("pure stop: the clean file is from another recording - camera copy KEPT")
        return
    time.sleep(3)                                # both files are finished a moment after Stop
    ok, why = False, "could not read the files"
    if not (shutil.which("ffprobe") or shutil.which("ffmpeg")):
        # no ffprobe on this PC: the clean file must be big and written until the end
        ok = size_of(clean) > 20 * 1024 * 1024 and abs(os.path.getmtime(clean) - os.path.getmtime(camera)) < 60
        why = "no ffprobe: clean file %d MB, written until the end: %s" % (size_of(clean) // 1048576, ok)
    else:
        for _ in range(15):                       # up to ~30 s for the files to be finished
            cd, kd = media_seconds(camera), media_seconds(clean)
            if cd is not None and kd is not None:
                ok, why = kd >= cd - 15, "clean %.0f s, camera copy %.0f s" % (kd, cd)
                if ok:
                    break
            time.sleep(2)
    if not ok:
        log("pure stop: camera copy KEPT (%s)" % why)
        return
    for _ in range(40):
        try:
            os.remove(camera)
            log("pure stop: deleted the camera copy (%s)" % why)
            return
        except OSError:
            time.sleep(0.5)
    log("pure stop: could not delete the camera copy %s (still in use?)" % camera)


def record_camera(t0, progress):
    """OBS is recording (camera + mic). Switch the clean file off for this recording."""
    obs = OBS()
    try:
        if not obs.call("GetRecordStatus").get("outputActive"):
            raise RuntimeError("OBS is not recording (was it stopped already?)")
        folder, mode = read_filter(obs)
        if mode == RECORD_WHILE_LIVE:
            log("CAMERA + MIC: clean recording belongs to the live stream, left running")
            return "kept"
        set_mode(obs, MODE_OFF)                   # set back to 3 by the OBS script at Stop Recording
    finally:
        obs.close()
    try:
        os.remove(PURE_FLAG)
    except OSError:
        pass
    progress("Removing the few seconds of clean file...")
    removed, left = [], []
    for _ in range(20):                           # the file closes a moment after it is switched off
        left = []
        for f in clean_files_created_since(folder, t0):
            if size_of(f) > SMALL_CLEAN_BYTES:
                continue
            try:
                os.remove(f)
                removed.append(f)
            except OSError:
                left.append(f)
        if not left:
            break
        time.sleep(0.5)
    log("CAMERA + MIC: clean recording off for this recording; removed %s; could not remove %s" % (removed, left))
    return "off"


def fullscreen_app_in_front():
    """True when another program fills its whole screen in front of everything (a game). The popup must
    then NOT take the focus: a full-screen game that loses focus minimises and stops drawing, so the clean
    file would freeze on one frame with no game sound."""
    try:
        import ctypes.wintypes as wt
        u = ctypes.windll.user32
        h = u.GetForegroundWindow()
        if not h:
            return False
        pid = wt.DWORD()
        u.GetWindowThreadProcessId(h, ctypes.byref(pid))
        if pid.value == os.getpid():
            return False
        cls = ctypes.create_unicode_buffer(256)
        u.GetClassNameW(h, cls, 256)
        if cls.value in ("Progman", "WorkerW", "Shell_TrayWnd"):     # the desktop / taskbar
            return False

        class MONITORINFO(ctypes.Structure):
            _fields_ = [("cbSize", wt.DWORD), ("rcMonitor", wt.RECT), ("rcWork", wt.RECT), ("dwFlags", wt.DWORD)]
        r, mi = wt.RECT(), MONITORINFO()
        mi.cbSize = ctypes.sizeof(MONITORINFO)
        u.GetWindowRect(h, ctypes.byref(r))
        u.MonitorFromWindow.restype = wt.HMONITOR
        if not u.GetMonitorInfoW(u.MonitorFromWindow(h, 2), ctypes.byref(mi)):   # 2 = nearest monitor
            return False
        m = mi.rcMonitor
        return r.left <= m.left and r.top <= m.top and r.right >= m.right and r.bottom >= m.bottom
    except Exception:
        return False


def popup_spot(W, H):
    """Top-left corner for a W x H popup, centred on a screen WITHOUT the game. The main (primary) screen shows
    the game (or the PS5 through the capture card's HDMI): a popup there sits over the game, can knock a
    full-screen game out of full screen, and is filmed by Display Capture. So: OBS's screen when that is not
    the main one; else (OBS moved onto the main screen, 2026-12-17 20:49) another screen; one screen: that one."""
    try:
        import ctypes.wintypes as wt
        u, k = ctypes.windll.user32, ctypes.windll.kernel32
        found = []

        def exe(pid):
            h = k.OpenProcess(0x1000, False, pid)               # PROCESS_QUERY_LIMITED_INFORMATION
            if not h:
                return ""
            try:
                buf, n = ctypes.create_unicode_buffer(1024), wt.DWORD(1024)
                return buf.value if k.QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(n)) else ""
            finally:
                k.CloseHandle(h)

        def cb(h, _):
            if u.IsWindowVisible(h) and not u.IsIconic(h):
                t = ctypes.create_unicode_buffer(256)
                u.GetWindowTextW(h, t, 256)
                if t.value.startswith("OBS "):
                    pid = wt.DWORD()
                    u.GetWindowThreadProcessId(h, ctypes.byref(pid))
                    if exe(pid.value).lower().endswith("obs64.exe"):
                        found.append(h)
                        return False
            return True

        u.EnumWindows(ctypes.WINFUNCTYPE(wt.BOOL, wt.HWND, wt.LPARAM)(cb), 0)

        class MONITORINFO(ctypes.Structure):
            _fields_ = [("cbSize", wt.DWORD), ("rcMonitor", wt.RECT), ("rcWork", wt.RECT), ("dwFlags", wt.DWORD)]
        mi = MONITORINFO()
        mi.cbSize = ctypes.sizeof(MONITORINFO)
        u.MonitorFromWindow.restype = wt.HMONITOR
        u.MonitorFromPoint.restype = wt.HMONITOR
        mon = u.MonitorFromWindow(found[0], 2) if found else u.MonitorFromPoint(wt.POINT(0, 0), 1)
        work = None
        if u.GetMonitorInfoW(mon, ctypes.byref(mi)):
            work = mi.rcWork
            if mi.dwFlags & 1:                                   # MONITORINFOF_PRIMARY = the game's screen
                others = []

                def mcb(hm, _dc, _rc, _lp):
                    m2 = MONITORINFO()
                    m2.cbSize = ctypes.sizeof(MONITORINFO)
                    if u.GetMonitorInfoW(hm, ctypes.byref(m2)) and not m2.dwFlags & 1:
                        r2 = m2.rcWork
                        others.append(((r2.right - r2.left) * (r2.bottom - r2.top), r2.left, r2.top, r2.right, r2.bottom))
                    return True
                u.EnumDisplayMonitors(None, None, ctypes.WINFUNCTYPE(wt.BOOL, wt.HMONITOR, wt.HDC,
                                                                     ctypes.POINTER(wt.RECT), wt.LPARAM)(mcb), 0)
                if others:
                    _, left, top, right, bottom = max(others)  # the biggest other screen
                    work = wt.RECT(left, top, right, bottom)
        if work is not None:
            r = work
            return r.left + max(0, (r.right - r.left - W) // 2), r.top + max(0, (r.bottom - r.top - H) // 3)
    except Exception as e:
        log("popup_spot: %s" % e)
    return None


def place(root, W, H):
    spot = popup_spot(W, H)
    if spot is None:
        sw, sh = root.winfo_screenwidth(), root.winfo_screenheight()
        spot = ((sw - W) // 2, (sh - H) // 3)
    log("popup at x %d, y %d" % spot)
    root.geometry("%dx%d+%d+%d" % (W, H, spot[0], spot[1]))      # "+-1080" = left of the main screen: fine


def bring_up(root, game_in_front):
    root.lift()
    if not game_in_front:          # over OBS / the desktop: take the focus so the keys work
        root.focus_force()


def show_record(demo=False, auto=None):
    import tkinter as tk

    t0 = time.time() - 8                          # OBS's recording (and the clean file) began just before
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except Exception:
        pass
    game_front = fullscreen_app_in_front()        # check before our own window exists
    if game_front:
        log("full-screen game in front: popup shown without taking the focus (no answer = pure gameplay)")
    rec_dir, clean_dir = folder_labels()

    BG, PANEL, FG, DIM = "#0e0f14", "#171922", "#eef0f6", "#8b8fa3"
    GREEN, GREEN_HI, PURPLE, PURPLE_HI = "#19c37d", "#22dd8f", "#7c4dff", "#9670ff"
    GREY = "#2a2d3a"

    root = tk.Tk()
    root.title("Advance OBS - What to record")
    root.configure(bg=PURPLE)
    root.overrideredirect(True)
    root.attributes("-topmost", True)
    W, H = 700, 380
    place(root, W, H)

    card = tk.Frame(root, bg=BG)
    card.place(x=2, y=2, width=W - 4, height=H - 4)

    top = tk.Frame(card, bg=PANEL, height=44)
    top.pack(fill="x")
    tk.Label(top, text="  \u25CF  REC", fg="#ff4d4d", bg=PANEL, font=("Segoe UI", 11, "bold")).pack(side="left", pady=10)
    tk.Label(top, text=brand() + "  //  RECORDING STARTED", fg=DIM, bg=PANEL,
             font=("Segoe UI", 10, "bold")).pack(side="left", padx=10)

    tk.Label(card, text="What do you want to record?", fg=FG, bg=BG,
             font=("Segoe UI", 22, "bold")).pack(pady=(22, 16))

    row = tk.Frame(card, bg=BG)
    row.pack()
    status = tk.Label(card, text="", fg=DIM, bg=BG, font=("Segoe UI", 10), wraplength=W - 60, justify="center")
    status.pack(pady=(16, 0))

    state = {"left": RECORD_COUNTDOWN_S, "done": False}

    def option(parent, title, lines, bg, hi, cmd):
        box = tk.Frame(parent, bg=bg, cursor="hand2", padx=18, pady=14)
        t = tk.Label(box, text=title, fg="#ffffff", bg=bg, font=("Segoe UI", 15, "bold"), cursor="hand2")
        d = tk.Label(box, text=lines, fg="#e8e8f0", bg=bg, font=("Segoe UI", 10), justify="center", cursor="hand2")
        t.pack()
        d.pack(pady=(6, 0))
        parts = (box, t, d)
        for w in parts:
            w.bind("<Button-1>", lambda e: cmd())
            w.bind("<Enter>", lambda e: [p.configure(bg=hi) for p in parts])
            w.bind("<Leave>", lambda e: [p.configure(bg=bg) for p in parts])
        box.parts = parts
        return box

    def paint(box, colour):
        for p in box.parts:
            p.configure(bg=colour)
            p.unbind("<Enter>")
            p.unbind("<Leave>")

    def finish(after_ms):
        root.after(after_ms, root.destroy)

    def run(work, ok_text_fn, chosen, other):
        paint(other, GREY)
        if demo:
            log("%s (demo, nothing changed)" % chosen)
            status.configure(text="Demo: this would record " + chosen + ".", fg=GREEN_HI)
            finish(1800)
            return
        results = queue.Queue()

        def worker():                             # background thread: no Tk calls here
            try:
                res = work(t0, lambda msg: results.put(("progress", msg)))
                results.put(("ok", res))
            except Exception as e:
                log("ERROR (%s): %s" % (chosen, e))
                results.put(("err", str(e)))

        def poll():                               # Tk thread
            try:
                while True:
                    kind, val = results.get_nowait()
                    if kind == "progress":
                        status.configure(text=val, fg=FG)
                        continue
                    if kind == "ok":
                        text, good = ok_text_fn(val)
                        status.configure(text=text, fg=GREEN_HI if good else "#ffb020")
                        finish(6000 if good else 12000)
                    else:
                        status.configure(text="\u26A0  " + val, fg="#ff6b6b")
                        finish(12000)
                    return
            except queue.Empty:
                root.after(100, poll)

        threading.Thread(target=worker, daemon=True).start()
        poll()

    def on_pure(*_, auto_pick=False):
        if state["done"]:
            return
        state["done"] = True
        status.configure(text=("No answer, so " if auto_pick else "") + "pure gameplay: starting...", fg=FG)

        def ok_text(res):
            clean, ok = res
            if ok:
                return ("\u2714  Recording pure gameplay: %s\nOBS shows its own recording as PAUSED, that is the camera "
                        "copy. Press Stop Recording when done; the camera copy is deleted then."
                        % os.path.basename(clean), True)
            return ("\u26A0  Clean gameplay did not start - is the game source showing a picture? "
                    "Nothing is lost: your camera + mic recording carries on instead.", False)

        run(record_pure, ok_text, "pure gameplay", cam_b)

    def on_camera(*_):
        if state["done"]:
            return
        state["done"] = True
        status.configure(text="Camera + mic: carrying on...", fg=FG)

        def ok_text(res):
            if res == "kept":
                return ("\u2714  Recording with camera + mic to %s. "
                        "The clean recording of your live stream keeps going." % rec_dir, True)
            return ("\u2714  Recording with camera + mic to %s (no clean file this time)." % rec_dir, True)

        run(record_camera, ok_text, "camera + mic", pure_b)

    cam_b = option(row, "CAMERA + MIC", "game + cam + mic + overlays\nsaved to " + short(rec_dir),
                   PURPLE, PURPLE_HI, on_camera)
    cam_b.pack(side="left", padx=10)
    pure_b = option(row, "PURE GAMEPLAY", "game picture + game sound only\nsaved to " + short(clean_dir),
                    GREEN, GREEN_HI, on_pure)
    pure_b.pack(side="left", padx=10)

    def tick():
        if state["done"]:
            return
        if state["left"] <= 0:
            on_pure(auto_pick=True)
            return
        status.configure(text="Pure gameplay in %d s   (C = camera + mic, G = pure gameplay)" % state["left"])
        state["left"] -= 1
        root.after(1000, tick)

    for k in ("c", "C"):
        root.bind("<%s>" % k, on_camera)
    for k in ("g", "G", "Return"):
        root.bind("<%s>" % k, on_pure)

    root.after(50, lambda: bring_up(root, game_front))
    if auto == "pure":
        root.after(1000, on_pure)
    elif auto == "camera":
        root.after(1000, on_camera)
    else:
        tick()
    root.mainloop()


# ---------------------------------------------------------------- the window
def show(demo=False, auto=None):
    """Stream question: STREAM + PURE GAMEPLAY (also save a clean game file) or ONLY STREAM."""
    import tkinter as tk

    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except Exception:
        pass
    game_front = fullscreen_app_in_front()        # check before our own window exists
    if game_front:
        log("full-screen game in front: popup shown without taking the focus (no answer = pure gameplay too)")

    BG, PANEL, FG, DIM = "#0e0f14", "#171922", "#eef0f6", "#8b8fa3"
    GREEN, GREEN_HI, PURPLE, PURPLE_HI = "#19c37d", "#22dd8f", "#7c4dff", "#9670ff"
    GREY = "#2a2d3a"
    _, clean_dir = folder_labels()

    root = tk.Tk()
    root.title("Advance OBS - Stream started")
    root.configure(bg=PURPLE)
    root.overrideredirect(True)
    root.attributes("-topmost", True)
    W, H = 720, 410
    place(root, W, H)

    card = tk.Frame(root, bg=BG)
    card.place(x=2, y=2, width=W - 4, height=H - 4)

    top = tk.Frame(card, bg=PANEL, height=44)
    top.pack(fill="x")
    tk.Label(top, text="  \u25CF  LIVE", fg="#ff4d4d", bg=PANEL, font=("Segoe UI", 11, "bold")).pack(side="left", pady=10)
    tk.Label(top, text=brand() + "  //  STREAM STARTED", fg=DIM, bg=PANEL,
             font=("Segoe UI", 10, "bold")).pack(side="left", padx=10)

    tk.Label(card, text="Also save your gameplay?", fg=FG, bg=BG,
             font=("Segoe UI", 22, "bold")).pack(pady=(20, 2))
    tk.Label(card, text="Your stream looks and sounds the same either way.", fg=DIM, bg=BG,
             font=("Segoe UI", 11)).pack(pady=(0, 14))

    row = tk.Frame(card, bg=BG)
    row.pack()
    status = tk.Label(card, text="", fg=DIM, bg=BG, font=("Segoe UI", 10), wraplength=W - 60, justify="center")
    status.pack(pady=(14, 0))

    state = {"left": COUNTDOWN_S, "done": False}

    def option(parent, title, lines, bg, hi, cmd):
        box = tk.Frame(parent, bg=bg, cursor="hand2", padx=16, pady=14)
        t = tk.Label(box, text=title, fg="#ffffff", bg=bg, font=("Segoe UI", 14, "bold"), cursor="hand2", width=24)
        d = tk.Label(box, text=lines, fg="#e8e8f0", bg=bg, font=("Segoe UI", 10), justify="center",
                     cursor="hand2", width=34)
        t.pack()
        d.pack(pady=(6, 0))
        parts = (box, t, d)
        for w in parts:
            w.bind("<Button-1>", lambda e: cmd())
            w.bind("<Enter>", lambda e: [p.configure(bg=hi) for p in parts])
            w.bind("<Leave>", lambda e: [p.configure(bg=bg) for p in parts])
        box.parts, box.title = parts, t
        return box

    def paint(box, colour):
        for p in box.parts:
            p.configure(bg=colour)
            p.unbind("<Enter>")
            p.unbind("<Leave>")

    def finish(after_ms):
        root.after(after_ms, root.destroy)

    def on_no(*_):
        if state["done"]:
            return
        state["done"] = True
        log("ONLY STREAM: no gameplay file" + (" (demo)" if demo else ""))
        paint(yes_b, GREY)
        status.configure(text="\u2714  Only streaming. No gameplay file is saved.", fg=FG)
        finish(1500)

    def on_yes(*_, auto=False):
        if state["done"]:
            return
        state["done"] = True
        paint(no_b, GREY)
        yes_b.title.configure(text="\u23FA  STARTING...")
        status.configure(text=("No answer, so " if auto else "") + "stream + pure gameplay: starting the clean file...",
                         fg=FG)
        if demo:
            log("STREAM + PURE GAMEPLAY (demo, nothing changed)")
            status.configure(text="Demo: this would save pure gameplay to " + short(clean_dir, 46) + ".", fg=GREEN_HI)
            finish(1800)
            return

        results = queue.Queue()

        def work():                              # background thread: no Tk calls here
            try:
                folder, t0 = start_clean_recording()
                for _ in range(16):              # up to 8 s for the file to appear
                    f = new_file_since(folder, t0)
                    if f:
                        log("file appeared: " + f)
                        results.put(("ok", os.path.basename(f)))
                        return
                    time.sleep(0.5)
                log("no file appeared in " + folder)
                results.put(("warn", "Switched on, but no file yet. Is the game (or the capture card) "
                                     "showing a picture in OBS?"))
            except Exception as e:
                log("ERROR: %s" % e)
                results.put(("err", str(e)))

        def poll():                              # Tk thread
            try:
                kind, text = results.get_nowait()
            except queue.Empty:
                root.after(100, poll)
                return
            if kind == "ok":
                yes_b.title.configure(text="\u2714  SAVING GAMEPLAY")
                status.configure(text="\u2714  Streaming + saving pure gameplay: " + text +
                                      "\nIt stops by itself when the stream ends.", fg=GREEN_HI)
                finish(4000)
            else:
                status.configure(text="\u26A0  " + text, fg="#ffb020" if kind == "warn" else "#ff6b6b")
                finish(9000)

        threading.Thread(target=work, daemon=True).start()
        poll()

    yes_b = option(row, "STREAM + PURE GAMEPLAY",
                   "also saves a clean game file\ngame picture + game sound only\n"
                   "no camera  \u2022  no mic  \u2022  no overlays\nsaved to " + short(clean_dir),
                   GREEN, GREEN_HI, on_yes)
    yes_b.pack(side="left", padx=10, fill="y")
    no_b = option(row, "ONLY STREAM",
                  "just go live\n(camera + mic stay on the stream)\nno gameplay file is saved\n ",
                  PURPLE, PURPLE_HI, on_no)
    no_b.pack(side="left", padx=10, fill="y")

    def tick():
        if state["done"]:
            return
        if state["left"] <= 0:
            on_yes(auto=True)
            return
        status.configure(text="Pure gameplay is saved too in %d s   (G = stream + pure gameplay, S = only stream)"
                              % state["left"])
        state["left"] -= 1
        root.after(1000, tick)

    for k in ("g", "G", "y", "Y", "Return"):
        root.bind("<%s>" % k, on_yes)
    for k in ("s", "S", "n", "N", "Escape"):
        root.bind("<%s>" % k, on_no)

    root.after(50, lambda: bring_up(root, game_front))
    if auto == "pure":
        root.after(1000, on_yes)
    elif auto == "stream":
        root.after(1000, on_no)
    else:
        tick()
    root.mainloop()


def main():
    global SOURCE
    args = sys.argv[1:]
    if "--source" in args and args.index("--source") + 1 < len(args):
        SOURCE = args[args.index("--source") + 1]
    if "--check" in args:
        obs = OBS()
        try:
            print("clean gameplay source:", ensure_source(obs))
            f = obs.call("GetSourceFilter", {"sourceName": SOURCE, "filterName": FILTER})
            s = f.get("filterSettings", {})
            print("connected; filter enabled:", f.get("filterEnabled"),
                  {k: s.get(k) for k in ("record_mode", "encoder", "target_usage", "cqp", "path")})
            print("streaming:", obs.call("GetStreamStatus").get("outputActive"),
                  "| recording:", obs.call("GetRecordStatus").get("outputActive"))
        finally:
            obs.close()
        return
    if "--drop-camera" in args:                    # Stop Recording of a pure gameplay recording
        arg = lambda k: args[args.index(k) + 1] if k in args and args.index(k) + 1 < len(args) else ""
        drop_camera(arg("--drop-camera"), arg("--clean"))
        return
    record = "--record" in args
    # one question of each kind at a time
    ctypes.windll.kernel32.CreateMutexW(None, False,
                                        "AdvanceOBS_AskRecordChoice" if record else "AdvanceOBS_AskCleanRecord")
    if ctypes.windll.kernel32.GetLastError() == 183:      # ERROR_ALREADY_EXISTS
        return
    auto = args[args.index("--auto") + 1] if "--auto" in args and args.index("--auto") + 1 < len(args) else None
    if record:
        show_record(demo="--demo" in args, auto=auto)
    else:
        show(demo="--demo" in args, auto=auto)


if __name__ == "__main__":
    main()
