"""ADVANCE OBS - OBS's own Stop Streaming / Stop Recording button plays the Outro first.

OBS doesn't let a script delay its Stop button: once it stops, the stream is cut that moment. But OBS
can ask "Stop Stream?" / "Stop Recording?" first (the installer switches that question on). While the
question is open, OBS keeps streaming. This helper sees the question the moment it opens (Windows
event hook, no polling), answers "No" for you, and switches to the Outro scene. auto_intro_outro.lua
stops the stream (+ Kick + recordings) by itself when the Outro video ends.

Stopped at once instead (no Outro; you never have to answer OBS's question):
  - the Outro is already playing (press Stop again to cut it short)
  - Stop Recording while you are also live (the stream goes on; the recording gets "(with outro)" later)
  - Stop Recording of a pure gameplay recording (it has no camera picture, an Outro adds nothing)
  - there is no "Outro" scene
Only if OBS can't be reached over its WebSocket is OBS's question left for you to answer.

Started hidden by intro_outro_controls.lua when OBS loads it:
    pythonw stop_with_outro.py --obs-pid <pid>
It quits by itself when that OBS closes. Only one copy runs. Log: Intro-Outro\\stop_with_outro.log
Only the Python standard library is used.
"""
import ctypes, ctypes.wintypes as wt, configparser, importlib.util, os, sys, time

HERE = os.path.dirname(os.path.abspath(__file__))
LOG = os.path.join(HERE, "stop_with_outro.log")
OUTRO = "Outro"
EVENT_OBJECT_SHOW = 0x8002
WINEVENT_OUTOFCONTEXT = 0x0000
WM_CLOSE = 0x0010
GA_ROOT = 2
QS_ALLINPUT = 0x04FF
PM_REMOVE = 0x0001
SYNCHRONIZE, QUERY_LIMITED = 0x00100000, 0x1000

user32 = ctypes.WinDLL("user32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
WinEventProc = ctypes.WINFUNCTYPE(None, wt.HANDLE, wt.DWORD, wt.HWND, wt.LONG, wt.LONG, wt.DWORD, wt.DWORD)
user32.SetWinEventHook.restype = wt.HANDLE
user32.SetWinEventHook.argtypes = [wt.DWORD, wt.DWORD, wt.HMODULE, WinEventProc, wt.DWORD, wt.DWORD, wt.DWORD]
user32.GetAncestor.restype = wt.HWND
user32.GetAncestor.argtypes = [wt.HWND, wt.UINT]
user32.PostMessageW.argtypes = [wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM]
kernel32.OpenProcess.restype = wt.HANDLE
user32.MsgWaitForMultipleObjects.argtypes = [wt.DWORD, ctypes.POINTER(wt.HANDLE), wt.BOOL, wt.DWORD, wt.DWORD]


def log(msg):
    try:
        with open(LOG, "a", encoding="utf-8") as f:
            f.write(time.strftime("%Y-%m-%d %H:%M:%S ") + msg + "\n")
        if os.path.getsize(LOG) > 200_000:
            lines = open(LOG, encoding="utf-8").read().splitlines()[-300:]
            open(LOG, "w", encoding="utf-8").write("\n".join(lines) + "\n")
    except OSError:
        pass


spec = importlib.util.spec_from_file_location("ask_clean_record", os.path.join(HERE, "ask_clean_record.py"))
acr = importlib.util.module_from_spec(spec)
spec.loader.exec_module(acr)          # its OBS class = the WebSocket client


def obs_exe(pid):
    h = kernel32.OpenProcess(QUERY_LIMITED, False, pid)
    if not h:
        return ""
    try:
        buf, n = ctypes.create_unicode_buffer(1024), wt.DWORD(1024)
        return buf.value if kernel32.QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(n)) else ""
    finally:
        kernel32.CloseHandle(h)


def question_titles(pid):
    """The window titles of OBS's two stop questions, in the language OBS uses."""
    titles = {"Stop Stream?": "stream", "Stop Recording?": "record"}
    lang = "en-US"
    try:
        cp = configparser.ConfigParser(interpolation=None, strict=False)
        cp.read(os.path.join(os.environ.get("APPDATA", ""), "obs-studio", "user.ini"), encoding="utf-8-sig")
        lang = cp.get("General", "Language", fallback="en-US") or "en-US"
    except Exception:
        pass
    exe = obs_exe(pid)
    if exe:
        root = os.path.dirname(os.path.dirname(os.path.dirname(exe)))
        path = os.path.join(root, "data", "obs-studio", "locale", lang + ".ini")
        try:
            for line in open(path, encoding="utf-8-sig"):
                key, _, val = line.strip().partition("=")
                if key in ("ConfirmStop.Title", "ConfirmStopRecord.Title"):
                    titles[val.strip().strip('"')] = "stream" if key == "ConfirmStop.Title" else "record"
        except OSError:
            pass
    return titles


def window_text(hwnd):
    buf = ctypes.create_unicode_buffer(256)
    user32.GetWindowTextW(hwnd, buf, 256)
    return buf.value


def on_question(hwnd, kind):
    try:
        o = acr.OBS(timeout=3)
    except Exception as e:
        log("Stop %s: OBS not reachable (%s) - OBS's question left to you" % (kind, e))
        return
    try:
        scenes = [s["sceneName"] for s in o.call("GetSceneList").get("scenes", [])]
        scene = o.call("GetCurrentProgramScene").get("currentProgramSceneName")
        streaming = bool(o.call("GetStreamStatus").get("outputActive"))
        rec = o.call("GetRecordStatus")
        recording, paused = bool(rec.get("outputActive")), bool(rec.get("outputPaused"))
        # pure gameplay = the flag file of ask_clean_record.py (OBS's recording is no longer paused for it)
        pure = os.path.exists(acr.PURE_FLAG)
        if (kind == "stream" and not streaming) or (kind == "record" and not recording):
            log("Stop %s: nothing to stop; OBS's question left to you" % kind)
            return
        why = None                                    # a reason to stop at once, without the Outro
        if OUTRO not in scenes:
            why = "there is no '%s' scene" % OUTRO
        elif scene == OUTRO:
            why = "pressed during the Outro"
        elif kind == "record" and streaming:
            why = "you are live, so only the recording stops (its outro is added to the file)"
        elif kind == "record" and pure:
            why = "pure gameplay recording (the camera copy is deleted anyway)"
        elif kind == "record" and paused:
            why = "the recording is paused (an Outro would not be recorded)"
        user32.PostMessageW(hwnd, WM_CLOSE, 0, 0)     # = "No": OBS keeps going, this helper decides
        if why:
            o.call("StopStream" if kind == "stream" else "StopRecord")
            log("Stop %s: stopped at once - %s" % (kind, why))
            return
        o.call("SetCurrentProgramScene", {"sceneName": OUTRO})
        log("Stop %s pressed: Outro playing, %s stops by itself when it ends"
            % (kind, "the stream (+ Kick + recordings)" if kind == "stream" else "the recording"))
    except Exception as e:
        log("Stop %s: error %s - OBS's question left to you" % (kind, e))
    finally:
        try:
            o.close()
        except Exception:
            pass


def main(argv):
    pid = int(argv[argv.index("--obs-pid") + 1]) if "--obs-pid" in argv else 0
    if not pid:
        print(__doc__)
        return 2
    kernel32.CreateMutexW(None, False, "AdvanceOBS_StopWithOutro")
    if ctypes.get_last_error() == 183 or kernel32.GetLastError() == 183:     # already running
        return 0
    proc = kernel32.OpenProcess(SYNCHRONIZE, False, pid)
    if not proc:
        log("OBS process %d not found" % pid)
        return 1
    titles = question_titles(pid)

    def callback(hook, event, hwnd, id_object, id_child, thread, ms):
        try:
            if id_object != 0 or id_child != 0 or not hwnd or user32.GetAncestor(hwnd, GA_ROOT) != hwnd:
                return
            kind = titles.get(window_text(hwnd))
            if kind:
                on_question(hwnd, kind)
        except Exception as e:
            log("callback error: %s" % e)

    proc_cb = WinEventProc(callback)          # keep a reference, or Python frees it
    hook = user32.SetWinEventHook(EVENT_OBJECT_SHOW, EVENT_OBJECT_SHOW, None, proc_cb, pid, 0, WINEVENT_OUTOFCONTEXT)
    if not hook:
        log("could not watch OBS (SetWinEventHook failed)")
        return 1
    log("watching OBS (pid %d) for %s" % (pid, " / ".join(sorted(titles))))
    handles = (wt.HANDLE * 1)(proc)
    msg = wt.MSG()
    while True:
        r = user32.MsgWaitForMultipleObjects(1, handles, False, 0xFFFFFFFF, QS_ALLINPUT)
        if r == 0:                            # OBS closed
            break
        while user32.PeekMessageW(ctypes.byref(msg), None, 0, 0, PM_REMOVE):
            user32.TranslateMessage(ctypes.byref(msg))
            user32.DispatchMessageW(ctypes.byref(msg))
    user32.UnhookWinEvent(hook)
    log("OBS closed - stop helper ends")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
