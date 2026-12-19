"""Advance OBS installer - sets up OBS Studio for one, two or all three setups:

  god  GOD MODE  - 2 PCs. This PC only streams + records. The gaming PC plays at full speed
                   (4K120); a passthrough capture card / HDMI splitter sends a copy into this PC.
  ps5  PS5       - PS5 -> capture card -> this PC (the card's HDMI OUT goes to your TV/monitor).
  pc   PC GAME   - games on this PC, captured directly (Game Capture). No capture card.

Every setup gets the same features (Intro on start, Outro + auto stop, YouTube + Kick together,
"Stream + pure gameplay, or only stream?", "Camera + mic or pure gameplay?", Stop Streaming /
Stop Recording play the Outro first, Live Chat dock (YouTube + Kick chat), Ctrl+Alt+O).
The scenes come from obs-templates\\collection_ps5.json / collection_pc.json = an exact copy of a tuned,
working PC (export_setup.py): square cam + border, socials, Live Subs, game sound, mic filters, volumes.

The easy way: Install.bat (opens the installer window, installer.ps1). This file is the engine. Options:
  --setups ps5,pc         which setups (default: asks)
  --rec-dir  D:\\YT        OBS recordings (camera + mic)
  --clean-dir D:\\Clean_Gameplay   clean gameplay files
  --capture "USB3 Video"  capture card name (default: found by itself)
  --webcam "Logi C270 HD WebCam"   webcam name (default: found by itself)
  --mic webcam            OBS mic for every setup (Game scene only): webcam = the webcam's own mic,
                          default = Windows' default mic, or a name, e.g. "Microphone (Audio Array AM-C1 Device)"
  --mic-ps5 / --mic-pc / --mic-god NAME   the mic of one setup (default: the mic that setup used on the
                          PC it was copied from, if it is plugged in here)
  --brand "MY CHANNEL"    name shown on the popups
  --stream-to youtube,kick   where you go live: youtube,kick (default) / youtube / kick / none.
                          Off = that platform gets no stream, no chat, no count and no logo on the stream.
                          Kick alone = Kick is OBS's own stream (Settings > Stream), no Aitum output.
  --youtube @handle       your YouTube channel (@handle, UC... id or a youtube.com link)
  --youtube-name NAME     the name under the YouTube logo on stream   --youtube-server URL   (default primary RTMPS)
  --kick-channel NAME     your Kick channel (name or kick.com link)   --kick-server URL  (default Kick's ingest)
  --instagram NAME        the name under the Instagram logo on stream
  --youtube-chat on|off / --kick-chat on|off   that chat in the Live Chat dock (default on; both off = no dock)
  --live-chat on|off      both chats at once
  --allow-no-card         install PS5 / God Mode even when no capture card is plugged in (default: stop)
  --default ps5           which setup OBS opens with   --no-shortcuts      no desktop icons
  --no-admin              OBS NOT as administrator (default: it is, so Game Capture can grab games that
                          run as admin; Windows asks once, the desktop icons then open OBS with no prompt)
  --yes                   take every default, ask nothing
  --probe                 print what this PC has + the defaults as JSON (for installer.ps1), change nothing
  --obs-config DIR        write to another OBS config folder (testing; settings.json is not changed)
  --log FILE              also write everything to FILE, last line EXITCODE=<n> (installer.ps1 reads it)
Stream keys (optional): the environment variables AO_KICK_KEY / AO_YT_KEY, or --key-file FILE = JSON
{"kick": "...", "youtube": "..."} (deleted after reading). They go only into OBS's own config files on
this PC and are never printed. Empty = keep the key OBS has (or paste it in OBS later); YouTube without a
key = Settings > Stream > Connect Account (recommended: Manage Broadcast + title sync work with it).
Only the Python standard library is used. The only download: a missing OBS plugin (Source Record, Aitum
Multistream), the tested build from its author's GitHub release, SHA-256 checked (PLUGIN_FILES). A zip of it
in Prerequisites\\ is used first (offline install).
"""
import argparse, base64, datetime, glob, json, os, re, secrets, shutil, struct, subprocess, sys, urllib.parse, uuid

HERE = os.path.dirname(os.path.abspath(__file__))
TPL = os.path.join(HERE, "obs-templates")
SETTINGS = os.path.join(HERE, "settings.json")

SETUPS = {
    "god": {"title": "God Mode", "dir": "AO_God_Mode", "game": "capture", "tpl": "collection_ps5.json",
            "what": "2-PC: this PC streams/records, the gaming PC plays at 4K120 (capture card fed by a splitter)"},
    "ps5": {"title": "PS5", "dir": "AO_PS5", "game": "capture", "tpl": "collection_ps5.json",
            "what": "PS5 -> capture card -> this PC"},
    "pc": {"title": "PC Game", "dir": "AO_PC_Game", "game": "pc", "tpl": "collection_pc.json",
           "what": "games on this PC (Game Capture), no capture card"},
}
ORDER = ["god", "ps5", "pc"]

PLUGIN_PAGES = {
    "source-record": "https://obsproject.com/forum/resources/source-record.1285/",
    "aitum-multistream": "https://obsproject.com/forum/resources/aitum-multistream.1991/",
}
# A missing plugin is downloaded from its author's own GitHub release: the exact builds this setup was tested
# with (OBS 33), saved in Prerequisites\ under the name below, SHA-256 checked before anything is unpacked.
PLUGIN_FILES = {
    "source-record": (
        "https://github.com/exeldro/obs-source-record/releases/download/0.5.0/source-record-0.5.0-windows-OBS33.zip",
        "76dace28442d8cbcd41635b2f9833ae26d16ee4886e49875728ae364f8436443",
        "source-record-0.5.0-windows-OBS33.zip"),
    "aitum-multistream": (
        "https://github.com/Aitum/obs-aitum-multistream/releases/download/1.0.9/aitum-multistream-windows-programdata.zip",
        "65e06cd8f6110c82f55daad82c792a2443cb74ea6c1a79ba7f48ed2a4df4ab60",
        "aitum-multistream-1.0.9-windows-programdata.zip"),
}
OBS_PLUGIN_MAJOR = 33           # the plugin builds above are made for OBS 33
KICK_SERVER = "rtmps://fa723fc1b171.global-contribute.live-video.net/"
YT_SERVER = "rtmps://a.rtmps.youtube.com:443/live2"
PLATFORMS = ("youtube", "kick")


def yt_channel(s):
    """'@name', 'UC...' id or any youtube.com link -> '@name' / 'UC...' ('' if none)."""
    s = (s or "").strip().rstrip("/")
    m = re.search(r"(UC[\w-]{22})", s) or re.search(r"(@[\w.\-]+)", s)
    if m:
        return m.group(1)
    m = re.search(r"youtube\.com/(?:c/|user/)?([\w.\-]+)", s)
    if m and m.group(1).lower() not in ("watch", "live", "channel"):
        return "@" + m.group(1)
    return "@" + s if re.fullmatch(r"[\w.\-]+", s) else s


def kick_slug(s):
    """'name' or a kick.com link -> 'name'."""
    s = (s or "").strip().rstrip("/")
    m = re.search(r"kick\.com/(?:popout/)?([\w-]+)", s)
    return (m.group(1) if m else s.lstrip("@")).lower()


def platforms_of(s):
    return [x for x in PLATFORMS if x in re.split(r"[,\s+]+", (s or "").lower())]

CAPTURE_RE = re.compile(r"usb3? video|video capture|capture|cam ?link|elgato|avermedia|live gamer|hd60|4k ?x|"
                        r"game ?capture|hdmi|ms21", re.I)
CAPTURE_AUDIO_RE = re.compile(r"digital audio interface|usb3|cam ?link|elgato|avermedia|live gamer|hd60|"
                              r"capture|hdmi|ms21", re.I)


# ------------------------------------------------------------------------------------------ helpers
def say(msg=""):
    print(msg, flush=True)


def ok(msg):
    say("  [OK]   " + msg)


def warn(msg):
    say("  [!!]   " + msg)


def appdata_sandbox():
    """The app folder Windows secretly sends our %APPDATA% writes to, or None.

    An app installed as a package (e.g. the Claude desktop app) gives the programs it starts a private copy
    of AppData: files go to %LOCALAPPDATA%\\Packages\\<app>\\LocalCache\\Roaming, and OBS opened from the
    desktop never sees them (it shows an empty "Untitled"). Checked by writing a probe file."""
    name = "advance_obs_probe_%s.tmp" % uuid.uuid4().hex
    probe = os.path.join(os.environ["APPDATA"], name)
    pattern = os.path.join(os.environ.get("LOCALAPPDATA", ""), "Packages", "*", "LocalCache", "Roaming", name)
    try:
        with open(probe, "w") as f:
            f.write("probe")
        hits = glob.glob(pattern)
    except OSError:
        return None
    finally:
        try:
            os.remove(probe)
        except OSError:
            pass
    return os.path.dirname(os.path.dirname(os.path.dirname(hits[0]))) if hits else None


def ask(question, default, auto):
    if auto:
        return default
    try:
        a = input("%s [%s]: " % (question, default)).strip()
    except EOFError:
        a = ""
    return a or default


def ps(script, env=None, timeout=60):
    """Run a PowerShell snippet, return its output lines."""
    e = dict(os.environ, **(env or {}))
    try:
        r = subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", script],
                           capture_output=True, text=True, timeout=timeout, env=e)
        return [l.strip() for l in r.stdout.splitlines() if l.strip()]
    except Exception:
        return []


def read_text(path):
    raw = open(path, "rb").read()
    bom = raw.startswith(b"\xef\xbb\xbf")
    return raw.decode("utf-8-sig"), bom


def write_text(path, text, bom=False):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as f:
        f.write((b"\xef\xbb\xbf" if bom else b"") + text.encode("utf-8"))


def write_json(path, obj):
    write_text(path, json.dumps(obj, indent=4, ensure_ascii=False) + "\n")


def load_json(path):
    try:
        return json.load(open(path, encoding="utf-8-sig"))
    except (OSError, ValueError):
        return {}


def ini_find(lines, section):
    start = None
    for i, l in enumerate(lines):
        if l.strip() == "[%s]" % section:
            start = i
            break
    if start is None:
        return None, None
    end = len(lines)
    for j in range(start + 1, len(lines)):
        if re.match(r"^\[.*\]\s*$", lines[j]):
            end = j
            break
    return start, end


def ini_get(text, section, key):
    lines = text.splitlines()
    s, e = ini_find(lines, section)
    if s is None:
        return None
    for l in lines[s + 1:e]:
        if l.split("=", 1)[0] == key:
            return l.split("=", 1)[1] if "=" in l else ""
    return None


def ini_set(text, section, key, value):
    lines = text.splitlines()
    s, e = ini_find(lines, section)
    if s is None:
        if lines and lines[-1].strip():
            lines.append("")
        lines += ["[%s]" % section, "%s=%s" % (key, value)]
    else:
        for j in range(s + 1, e):
            if lines[j].split("=", 1)[0] == key:
                lines[j] = "%s=%s" % (key, value)
                break
        else:
            ins = e
            while ins - 1 > s and not lines[ins - 1].strip():
                ins -= 1
            lines.insert(ins, "%s=%s" % (key, value))
    return "\n".join(lines) + "\n"


KSCATEGORY_CAPTURE = "{65e8773d-8f56-11d0-a3b9-00a0c9223196}"


def dshow_id(name, instance_id=""):
    """OBS stores a camera / capture card as 'Name:DevicePath' with # and : encoded. The path of a USB
    (UVC) device is its Windows instance id in the form \\\\?\\usb#vid_..#..#{KSCATEGORY_CAPTURE}\\global.
    Audio devices are stored by name only ('Name:')."""
    if not name:
        return ""
    enc = lambda s: s.replace("#", "#22").replace(":", "#3A")
    path = ""
    if instance_id:
        path = "\\\\?\\" + instance_id.lower().replace("\\", "#") + "#" + KSCATEGORY_CAPTURE + "\\global"
    return enc(name) + ":" + enc(path)


def plain(name):
    """'Microphone (5- Audio Array AM-C1 Device)' -> 'microphone (audio array am-c1 device)'. Windows puts a
    number in front of a USB audio device's name that changes when it is plugged into another port."""
    return re.sub(r"\(\d+- ", "(", name or "").strip().lower()


# ------------------------------------------------------------------------------------------ checks
def find_obs():
    exe = None
    try:
        import winreg
        for hive in (winreg.HKEY_LOCAL_MACHINE, winreg.HKEY_CURRENT_USER):
            try:
                with winreg.OpenKey(hive, r"SOFTWARE\OBS Studio") as k:
                    d = winreg.QueryValueEx(k, "")[0]
                    if os.path.isfile(os.path.join(d, "bin", "64bit", "obs64.exe")):
                        exe = os.path.join(d, "bin", "64bit", "obs64.exe")
                        break
            except OSError:
                pass
    except ImportError:
        pass
    if not exe:
        for d in (os.environ.get("ProgramFiles", r"C:\Program Files"), r"C:\Program Files"):
            p = os.path.join(d, "obs-studio", "bin", "64bit", "obs64.exe")
            if os.path.isfile(p):
                exe = p
                break
    if not exe:
        return None, None
    ver = ps("(Get-Item -LiteralPath $env:AO_EXE).VersionInfo.ProductVersion", {"AO_EXE": exe})
    return exe, (ver[0] if ver else "")


def obs_major(ver):
    m = re.match(r"(\d+)", ver or "")
    return int(m.group(1)) if m else 0


def obs_running():
    try:
        out = subprocess.run(["tasklist", "/FI", "IMAGENAME eq obs64.exe", "/NH"],
                             capture_output=True, text=True).stdout
        return "obs64.exe" in out.lower()
    except Exception:
        return False


def plugin_installed(name, obs_exe):
    obs_dir = os.path.dirname(os.path.dirname(os.path.dirname(obs_exe))) if obs_exe else ""
    places = [os.path.join(os.environ.get("ProgramData", r"C:\ProgramData"), "obs-studio", "plugins", name,
                           "bin", "64bit", name + ".dll"),
              os.path.join(obs_dir, "obs-plugins", "64bit", name + ".dll")]
    return any(os.path.isfile(p) for p in places)


def plugin_zip(name):
    zips = sorted(glob.glob(os.path.join(HERE, "Prerequisites", name + "*.zip")))
    return zips[-1] if zips else ""


def download_plugin(name, url=None):
    """A missing plugin: its tested build (PLUGIN_FILES) from the author's GitHub release into Prerequisites\\.
    Kept only when the SHA-256 matches. Returns the zip's path, or '' (offline, blocked, changed file)."""
    import hashlib, urllib.request
    src, sha, fname = PLUGIN_FILES[name]
    dest = os.path.join(HERE, "Prerequisites", fname)
    part = dest + ".part"
    try:
        os.makedirs(os.path.dirname(dest), exist_ok=True)
        h, size = hashlib.sha256(), 0
        req = urllib.request.Request(url or src, headers={"User-Agent": "advance-obs-installer"})
        with urllib.request.urlopen(req, timeout=60) as r, open(part, "wb") as f:
            while True:
                b = r.read(1 << 16)
                if not b:
                    break
                size += len(b)
                if size > 64 << 20:
                    raise ValueError("bigger than expected")
                h.update(b)
                f.write(b)
        if h.hexdigest() != sha:
            raise ValueError("the file's checksum does not match the tested build (damaged or changed)")
        os.replace(part, dest)
        return dest
    except (OSError, ValueError) as e:          # urllib's URLError / HTTPError are OSErrors
        warn("could not download plugin %s: %s" % (name, e))
        try:
            os.remove(part)
        except OSError:
            pass
        return ""


def install_plugin_zip(name, obs_exe):
    """Offline plugin install: a '<name>*.zip' in Prerequisites\\ is unpacked into ProgramData\\obs-studio."""
    import zipfile
    zp = plugin_zip(name)
    if not zp:
        return False
    base = os.path.join(os.environ.get("ProgramData", r"C:\ProgramData"), "obs-studio")
    try:
        with zipfile.ZipFile(zp) as z:
            members = z.namelist()
            # two zip layouts: "plugins/<name>/..." or "<name>/..."
            dest = base if members and members[0].startswith("plugins/") else os.path.join(base, "plugins")
            root = os.path.realpath(dest)
            for m in members:
                if not os.path.realpath(os.path.join(dest, m)).startswith(root + os.sep):
                    raise ValueError("unsafe path in zip: " + m)
            os.makedirs(dest, exist_ok=True)
            z.extractall(dest)
        # some zips are flat (plugins/<name>/<name>.dll): OBS loads plugins/<name>/bin/64bit/<name>.dll
        pdir = os.path.join(base, "plugins", name)
        b64 = os.path.join(pdir, "bin", "64bit")
        for ext in (".dll", ".pdb"):
            flat = os.path.join(pdir, name + ext)
            if os.path.isfile(flat):
                os.makedirs(b64, exist_ok=True)
                os.replace(flat, os.path.join(b64, name + ext))
    except (OSError, ValueError, zipfile.BadZipFile) as e:
        warn("could not install %s from %s: %s" % (name, os.path.basename(zp), e))
        return False
    return plugin_installed(name, obs_exe)


def find_pythonw():
    p = os.path.join(os.path.dirname(sys.executable), "pythonw.exe")
    return p if os.path.isfile(p) else ""


def has_tkinter():
    try:
        import tkinter  # noqa: F401
        return True
    except ImportError:
        return False


def gpu_names():
    return ps("Get-CimInstance Win32_VideoController | ForEach-Object { $_.Name }")


def video_devices():
    """{friendly name: Windows instance id} of the cameras / capture cards plugged in right now."""
    out = {}
    for line in ps("Get-PnpDevice -PresentOnly -Class Camera,Image -Status OK -ErrorAction SilentlyContinue | "
                   "ForEach-Object { $_.FriendlyName + '|' + $_.InstanceId }"):
        name, _, inst = line.partition("|")
        if name and name not in out:
            out[name] = inst
    return out


def audio_inputs():
    """{friendly name: OBS wasapi device_id} of the audio inputs (mics, capture card audio) plugged in now.
    OBS's id is the endpoint id, lower case: SWD\\MMDEVAPI\\{0.0.1.00000000}.{GUID} -> {0.0.1.00000000}.{guid}"""
    out = {}
    for line in ps("Get-PnpDevice -PresentOnly -Class AudioEndpoint -Status OK -ErrorAction SilentlyContinue | "
                   "Where-Object { $_.InstanceId -like '*{0.0.1.*' } | "
                   "ForEach-Object { $_.FriendlyName + '|' + $_.InstanceId }"):
        name, _, inst = line.partition("|")
        if name and inst:
            out.setdefault(name, inst.rsplit("\\", 1)[-1].lower())
    return out


def find_by_name(names, want):
    """The entry of names that is want: exactly, then without Windows' '(5- ' numbers, then contained."""
    if not want:
        return None
    w = plain(want)
    return next((n for n in names if n == want), None) or next((n for n in names if plain(n) == w), None) or \
        next((n for n in names if w in plain(n)), None)


def pick_mic(want, webcam, mics):
    """(name, device_id) for the OBS mic. want: 'webcam', 'default' or (part of) a mic's name.
    (None, 'default') when it is not plugged in."""
    want = (want or "webcam").strip()
    if want.lower() == "default":
        return "Windows default mic", "default"
    if want.lower() == "webcam":
        hit = next((n for n in mics if webcam and plain(webcam) in plain(n)), None)
    else:
        hit = find_by_name(mics, want)
    return (hit, mics[hit]) if hit else (None, "default")


def main_monitor():
    """((width, height) of the main monitor in real pixels, its Windows id as OBS's Display Capture saves it),
    each None when unknown. The main monitor = the one at 0,0, where full-screen games run."""
    size, mon_id = None, ""
    try:
        import ctypes, ctypes.wintypes as wt
        u = ctypes.WinDLL("user32")
        try:
            u.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
        except (AttributeError, OSError):
            pass

        class MI(ctypes.Structure):
            _fields_ = [("cbSize", wt.DWORD), ("rcMonitor", wt.RECT), ("rcWork", wt.RECT), ("dwFlags", wt.DWORD),
                        ("szDevice", wt.WCHAR * 32)]

        class DD(ctypes.Structure):
            _fields_ = [("cb", wt.DWORD), ("DeviceName", wt.WCHAR * 32), ("DeviceString", wt.WCHAR * 128),
                        ("StateFlags", wt.DWORD), ("DeviceID", wt.WCHAR * 128), ("DeviceKey", wt.WCHAR * 128)]
        u.MonitorFromPoint.restype = wt.HANDLE
        u.MonitorFromPoint.argtypes = [wt.POINT, wt.DWORD]
        mi = MI()
        mi.cbSize = ctypes.sizeof(mi)
        if u.GetMonitorInfoW(u.MonitorFromPoint(wt.POINT(0, 0), 1), ctypes.byref(mi)):
            r = mi.rcMonitor
            if r.right - r.left > 0 and r.bottom - r.top > 0:
                size = (r.right - r.left, r.bottom - r.top)
            dd = DD()
            dd.cb = ctypes.sizeof(dd)
            if u.EnumDisplayDevicesW(mi.szDevice, 0, ctypes.byref(dd), 1) and dd.StateFlags & 1:   # interface name
                mon_id = dd.DeviceID
    except Exception:
        pass
    return size, mon_id


def pc_canvas(size):
    """PC Game canvas = the main monitor's size (recordings keep the game's full resolution), at most
    3840x2160 (H.264 encoders stop at 4096). Intro-Outro\\screen_watch.py keeps it in step later."""
    size = size or (1920, 1080)
    f = min(1.0, 3840 / size[0], 2160 / size[1])
    return int(size[0] * f) // 2 * 2, int(size[1] * f) // 2 * 2


def admin_tasks():
    return ps("(Get-ScheduledTask -TaskPath '\\Advance OBS\\' -ErrorAction SilentlyContinue).TaskName")


# ------------------------------------------------------------------------------------------ encoders
def pick_encoders(gpus):
    up = [g.upper() for g in gpus]
    nv = any("NVIDIA" in g for g in up)
    amd = any("AMD" in g or "RADEON" in g for g in up)
    intel = any("INTEL" in g for g in up)
    stream = "nvenc" if nv else "amd" if amd else "qsv" if intel else "x264"
    # the clean file goes to Intel Quick Sync when the PC has an Intel GPU (keeps the main GPU free)
    clean = "qsv" if intel else stream
    return stream, clean


ENC = {   # OBS encoder id, stream settings (YouTube), recording settings, Simple-mode name
    "nvenc": ("obs_nvenc_h264_tex",
              # YouTube 12000 = its 1080p60 value (user 2026-12-13 "max"); p7 (2026-12-17 "make it p7")
              {"rate_control": "CBR", "bitrate": 12000, "preset": "p7", "preset2": "p7", "tune": "hq",
               "multipass": "qres", "profile": "high", "keyint_sec": 2, "bf": 2, "lookahead": False, "psycho_aq": True},
              # recordings: highest quality (user 2026-12-17), CQP 16 p7.
              # OBS 33's NVENC reads "preset"; "preset2" (old NVENC) is ignored (everything ran p5 until 2026-12-17)
              {"rate_control": "CQP", "cqp": 16, "preset": "p7", "preset2": "p7", "tune": "hq", "multipass": "qres",
               "profile": "high", "keyint_sec": 2, "bf": 2, "psycho_aq": True}, "nvenc"),
    "amd": ("h264_texture_amf",
            {"rate_control": "CBR", "bitrate": 12000, "preset": "quality", "profile": "high", "keyint_sec": 2, "bf": 2},
            {"rate_control": "CQP", "cqp": 16, "preset": "quality", "profile": "high", "keyint_sec": 2, "bf": 2}, "amd"),
    "qsv": ("obs_qsv11_v2",
            {"rate_control": "CBR", "bitrate": 12000, "target_usage": "TU2", "profile": "high", "keyint_sec": 2,
             "bframes": 2},
            {"rate_control": "CQP", "cqp": 16, "target_usage": "TU1", "profile": "high", "keyint_sec": 2,
             "bframes": 2}, "qsv"),
    "x264": ("obs_x264",
             {"rate_control": "CBR", "bitrate": 6000, "preset": "veryfast", "profile": "high", "keyint_sec": 2},
             {"rate_control": "CRF", "crf": 20, "preset": "veryfast", "profile": "high", "keyint_sec": 2}, "x264"),
}
KICK_MAX_KBPS = 8000   # Kick's own encode (user 2026-12-13: "Lighter on GPU" off, Kick at its max)

# encoder keys of the "Clean Recording" filter, replaced for each PC's GPU
CLEAN_ENC_KEYS = {"encoder", "rate_control", "cqp", "qpi", "qpp", "qpb", "target_usage", "latency", "bframes", "bf",
                  "preset", "preset2", "tune", "multipass", "crf", "profile", "keyint_sec", "bitrate"}


def clean_filter_settings(kind, clean_dir, base=None):
    """The "Clean Recording" (Source Record) filter: the template's settings (which game audio, mode ...) with
    this PC's folder + encoder. Mode 3 = records while OBS records (the popups switch it per recording)."""
    s = {k: v for k, v in (base or {}).items() if k not in CLEAN_ENC_KEYS}
    for k, v in (("stream_mode", 0), ("replay_buffer", False), ("different_audio", False),
                 ("filename_formatting", "%CCYY-%MM-%DD_%hh-%mm-%ss_clean"), ("rec_format", "hybrid_mp4"),
                 ("audio_encoder", "ffmpeg_aac"), ("audio_bitrate", 320)):   # game sound at full quality
        s.setdefault(k, v)
    s.update({"record_mode": 3, "path": clean_dir.replace("\\", "/"), "encoder": kind, "keyint_sec": 2,
              "profile": "high"})
    if kind == "qsv":
        s.update({"target_usage": "TU1", "rate_control": "CQP", "cqp": 16, "qpi": 16, "qpp": 16, "qpb": 16,
                  "latency": "normal", "bframes": 2, "bf": 2})
    elif kind == "nvenc":
        # no Intel GPU: NVENC, CQP 16 like the recording; p5 keeps a 4th NVENC encode light
        s.update({"rate_control": "CQP", "cqp": 16, "preset": "p5", "preset2": "p5", "tune": "hq",
                  "multipass": "qres", "bf": 2})
    elif kind == "amd":
        s.update({"rate_control": "CQP", "cqp": 16, "preset": "quality", "bf": 2})
    else:
        s.update({"rate_control": "CRF", "crf": 16, "preset": "veryfast"})
    return s


# ------------------------------------------------------------------------------------------ videos
def find_video(kind):
    vids = [v for v in sorted(glob.glob(os.path.join(HERE, "Intro-Outro", "*%s*.mp4" % kind)))
            if "(with" not in os.path.basename(v)]
    return vids[0] if vids else ""


def make_placeholder(kind, brand, seconds):
    """A simple dark card with your channel name, made with ffmpeg (only if there is no video)."""
    ff = shutil.which("ffmpeg")
    if not ff:
        return ""
    out = os.path.join(HERE, "Intro-Outro", "%s.mp4" % kind)
    name = re.sub(r"[^A-Za-z0-9 _-]", "", brand).strip() or "ADVANCE OBS"
    sub = "STARTING" if kind == "Intro" else "THANKS FOR WATCHING"
    font = "C\\:/Windows/Fonts/arialbd.ttf"
    vf = ("drawtext=fontfile='%s':text='%s':fontcolor=white:fontsize=120:x=(w-text_w)/2:y=(h-text_h)/2-50,"
          "drawtext=fontfile='%s':text='%s':fontcolor=0xa78bfa:fontsize=44:x=(w-text_w)/2:y=(h/2)+70,"
          "fade=t=in:st=0:d=0.5,fade=t=out:st=%.1f:d=0.5" % (font, name, font, sub, seconds - 0.5))
    cmd = [ff, "-y", "-loglevel", "error", "-f", "lavfi", "-i", "color=c=0x13101f:s=1920x1080:r=60:d=%d" % seconds,
           "-f", "lavfi", "-i", "anullsrc=r=48000:cl=stereo", "-t", str(seconds), "-vf", vf,
           "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest", out]
    try:
        subprocess.run(cmd, check=True, timeout=120)
        return out
    except Exception as e:
        warn("could not make a placeholder %s video: %s" % (kind, e))
        return ""


# ------------------------------------------------------------------------------------------ build
def page_url(folder, page, query=None):
    """file:/// URL of one of this folder's pages, for a Browser source (+ ?key=value for the non-empty values)."""
    url = "file:///" + urllib.parse.quote(os.path.join(HERE, folder, page).replace("\\", "/"), safe="/:")
    q = urllib.parse.urlencode([(k, v) for k, v in (query or {}).items() if v])
    return url + ("?" + q if q else "")


def template(setup):
    return load_json(os.path.join(TPL, setup["tpl"]))


def template_hints(setup):
    """Device names the template's PC used (export_setup.py), e.g. {"mic": "Microphone (Audio Array ...)"}."""
    return template(setup).get("advance_obs", {}).get("device_hints", {})


def fit_canvas(d, w, h):
    """Place every item for a w x h canvas. OBS 33 keeps positions relative to the canvas (pos_rel etc.,
    reference 1920x1080); the absolute values are written too, for older OBS."""
    d["resolution"] = {"x": w, "y": h}
    for s in d["sources"]:
        if s["id"] != "scene":
            continue
        for i in s["settings"].get("items", []):
            if "pos_rel" in i:
                i["pos"] = {"x": round(i["pos_rel"]["x"] * h / 2 + w / 2, 2) + 0.0,
                            "y": round(i["pos_rel"]["y"] * h / 2 + h / 2, 2) + 0.0}
            if "bounds_rel" in i:
                i["bounds"] = {"x": round(i["bounds_rel"]["x"] * h / 2, 2) + 0.0,
                               "y": round(i["bounds_rel"]["y"] * h / 2, 2) + 0.0}
            if "scale_rel" in i:
                ref = (i.get("scale_ref") or {}).get("y") or 1080.0
                i["scale"] = {"x": i["scale_rel"]["x"] * h / ref, "y": i["scale_rel"]["y"] * h / ref}


def build_collection(setup, paths, devices, clean_kind, stream_kind, canvas):
    txt = open(os.path.join(TPL, setup["tpl"]), encoding="utf-8").read()
    rep = {"{{NAME}}": setup["title"], "{{ROOT}}": HERE.replace("\\", "/"),
           "{{INTRO_VIDEO}}": paths["intro"].replace("\\", "/"), "{{OUTRO_VIDEO}}": paths["outro"].replace("\\", "/"),
           "{{CLEAN_DIR}}": paths["clean"].replace("\\", "/"),
           # on the stream (Game scene): "Live Subs" = YouTube subs + Kick followers, 2 lines in the top-right corner;
           # square webcam + "Webcam Ring" (its border); "Socials Row" = YouTube / Instagram / Kick logos + your name below the cam
           "{{LIVE_SUBS_URL}}": page_url("Live-Chat", "live_subs.html"),
           "{{RING_URL}}": page_url("Overlays", "cam_frame.html"),
           "{{SOCIALS_URL}}": page_url("Overlays", "socials.html", paths.get("socials")),
           "{{WEBCAM_ID}}": dshow_id(devices["webcam"], devices["ids"].get(devices["webcam"], "")),
           "{{CAPTURE_ID}}": dshow_id(devices["capture"], devices["ids"].get(devices["capture"], "")),
           "{{CAPTURE_DSHOW_AUDIO_ID}}": dshow_id(devices["capture_audio"]),
           # the game sound of the PS5 = the card's audio input as a Windows (WASAPI) source "Game Audio":
           # the card's own DirectShow audio stayed silent in OBS on the main PC (2026-12-09)
           "{{CAPTURE_AUDIO_ID}}": devices.get("capture_audio_id") or "",
           "{{MIC_ID}}": devices.get("mic_id") or "default",
           "{{MONITOR_ID}}": devices.get("monitor_id") or ""}
    for k, v in rep.items():
        txt = txt.replace(k, json.dumps(v)[1:-1])
    d = json.loads(txt)
    hints = d.pop("advance_obs", {}).get("device_hints", {})
    for s in d["sources"]:
        st = s.get("settings", {})
        if s["id"] == "dshow_input" and s["name"] == "Webcam" and devices["webcam"] != hints.get("webcam"):
            # another webcam than the template's: its own default mode (the template's 720p30 MJPEG fits a C270)
            for k in ("resolution", "last_resolution", "frame_interval", "video_format"):
                st.pop(k, None)
            st["res_type"] = 0
        if s["id"] == "dshow_input" and s["name"] == "Capture Card" and devices["capture"] != hints.get("capture"):
            # another card: 1920x1080 at 60 fps, any format (the template's YUY2 is the MS2130's best)
            st.pop("video_format", None)
            st.update({"res_type": 1, "resolution": "1920x1080", "last_resolution": "1920x1080",
                       "frame_interval": 166667})
        for f in s.get("filters", []):
            if f["id"] == "source_record_filter":
                f["settings"] = clean_filter_settings(clean_kind, paths["clean"], f.get("settings"))
    if not devices["webcam"]:
        for s in d["sources"]:
            if s["id"] == "scene" and s["name"] == "Game":
                for i in s["settings"]["items"]:
                    if i["name"] in ("Webcam", "Webcam Border", "Webcam Ring"):
                        i["visible"] = False
    for m in d.get("modules", {}).get("scripts-tool", []):
        if m.get("path", "").endswith("intro_outro_controls.lua"):
            # "Lighter on GPU" (Kick reuses YouTube's encode): only without a hardware encoder
            m.setdefault("settings", {})["share_main_encoder"] = stream_kind == "x264"
    fit_canvas(d, *canvas)
    for s in d.get("sources", []):
        # "Game Cover" (black, under Intro / Outro / Break: keeps Game Capture hooked off the Game scene)
        if s.get("id") == "color_source" and s.get("name") == "Game Cover":
            s.setdefault("settings", {}).update(width=canvas[0], height=canvas[1])
    d["current_scene"] = d["current_program_scene"] = "Game"
    return d


def build_profile(setup, rec_dir, stream_kind, canvas):
    enc_id, s_set, r_set, simple = ENC[stream_kind]
    ini = open(os.path.join(TPL, "basic.ini"), encoding="utf-8").read()
    ini = ini.replace("{{NAME}}", setup["title"]).replace("{{REC_DIR}}", rec_dir.replace("\\", "/"))
    for k in ("Encoder", "RecEncoder"):
        ini = ini_set(ini, "AdvOut", k, enc_id)
    w, h = canvas
    for k, v in (("BaseCX", w), ("BaseCY", h), ("OutputCX", w), ("OutputCY", h)):
        ini = ini_set(ini, "Video", k, str(v))
    if h > 1080:
        # user 2026-12-17: Start Recording = the game's own resolution, the stream stays 1080p
        for k, v in (("Rescale", "true"), ("RescaleRes", "%dx1080" % (round(w * 1080 / h / 2) * 2)),
                     ("RescaleFilter", "4"), ("RecRescale", "false")):   # 4 = Lanczos
            ini = ini_set(ini, "AdvOut", k, v)
    for k in ("StreamEncoder", "RecEncoder"):
        ini = ini_set(ini, "SimpleOutput", k, simple)
    ini = ini_set(ini, "SimpleOutput", "VBitrate", str(s_set["bitrate"]))
    svc = json.load(open(os.path.join(TPL, "service.json"), encoding="utf-8"))
    return ini, s_set, r_set, svc


# Docks OBS adds by itself after YouTube "Connect Account" that the Live Chat dock replaces:
# the "YouTube Live Control Panel" and OBS's own YouTube chat. Hidden (not deleted): Docks menu shows them again.
HIDE_DOCKS = {"youtubeLiveControlPanel", "ytChat"}


def hide_docks(state_b64, names):
    """OBS keeps its dock layout as a Qt QMainWindow::saveState blob (base64, user.ini DockState).
    Untick 'visible' for the named docks. Returns (new base64, names hidden); anything unfamiliar -> unchanged."""
    try:
        b = bytearray(base64.b64decode(state_b64))
        p = [8]                                    # skip version marker + version
        hidden = []

        def u8():
            p[0] += 1
            return b[p[0] - 1]

        def i32():
            p[0] += 4
            return struct.unpack_from(">i", b, p[0] - 4)[0]

        def qstr():
            n = struct.unpack_from(">I", b, p[0])[0]
            p[0] += 4
            if n == 0xFFFFFFFF:
                return None
            p[0] += n
            return bytes(b[p[0] - n:p[0]]).decode("utf-16-be")

        def area_info():
            m = u8()
            if m == 0xFA:                          # tabbed group: index of the current tab
                i32()
            elif m != 0xFC:                        # else: a plain sequence
                raise ValueError("marker")
            u8()                                   # orientation
            for _ in range(i32()):
                k = u8()
                if k == 0xFB:                      # a dock: name, flags, 4 ints (pos/size or geometry)
                    name, at = qstr(), p[0]
                    flags = u8()
                    for _ in range(4):
                        i32()
                    if name in names and flags & 1:
                        b[at] = flags & ~1
                        hidden.append(name)
                elif k == 0xFC:                    # a nested group
                    for _ in range(4):
                        i32()
                    area_info()
                else:
                    raise ValueError("item")

        if u8() != 0xFD:
            raise ValueError("dock marker")
        for _ in range(i32()):                     # dock areas: id, width, height, contents
            i32(); i32(); i32()
            area_info()
        return base64.b64encode(bytes(b)).decode(), hidden
    except Exception:
        return state_b64, []


def kick_output(stream_kind):
    """Aitum Multistream "Kick" output: its own encode (not YouTube's), at Kick's max."""
    enc_id, s_set, _, _ = ENC[stream_kind]
    return {"name": "Kick", "enabled": True, "stream_server": KICK_SERVER, "stream_key": "", "advanced": True,
            "video_encoder": enc_id, "video_encoder_settings": dict(s_set, bitrate=min(KICK_MAX_KBPS, s_set["bitrate"])),
            "audio_encoder": "ffmpeg_aac", "audio_encoder_settings": {"bitrate": 160}, "audio_track": 0,
            "scale": False, "frame_rate_divisor": 1, "scale_type": 3}


# ------------------------------------------------------------------------------------------ choices
def setup_keys(pick):
    chosen = []
    for p in re.split(r"[,\s]+", (pick or "").strip().lower()):
        k = {"1": "god", "2": "ps5", "3": "pc", "pcgame": "pc", "pc game": "pc"}.get(p, p)
        if k in SETUPS and k not in chosen:
            chosen.append(k)
    chosen.sort(key=ORDER.index)
    return chosen


def resolve_devices(a, old, chosen):
    """The capture card, webcam, card audio and the mic of every setup: what you passed, else what the
    template's PC used (if it is plugged in here), else what settings.json says, else found by itself."""
    ids = video_devices()
    vids = list(ids)
    inputs = audio_inputs()
    hints = {k: template_hints(SETUPS[k]) for k in ORDER}
    first_hint = lambda key: next((hints[k].get(key) for k in chosen + ORDER if hints[k].get(key)), "")

    capture = a.capture or find_by_name(vids, first_hint("capture")) or \
        next((v for v in vids if CAPTURE_RE.search(v)), "")
    others = [v for v in vids if v != capture]
    webcam = a.webcam or find_by_name(others, first_hint("webcam")) or \
        next((v for v in others if not re.search(r"integrated|\bir\b", v, re.I)), others[0] if others else "")
    cap_audio = find_by_name(inputs, first_hint("capture_audio"))
    if not cap_audio:
        card_words = [w for w in re.findall(r"usb\d|\w{4,}", (capture or "").lower()) if w != "video"]
        pool = [x for x in inputs if CAPTURE_AUDIO_RE.search(x) and not x.lower().startswith("microphone")]
        cap_audio = next((x for x in pool if any(w in x.lower() for w in card_words)), pool[0] if pool else "")
    mics = {}
    for k in ORDER:
        explicit = getattr(a, "mic_" + k, None) or a.mic
        if explicit:
            want = explicit
        else:
            want = next((w for w in (old.get("mic_" + k), hints[k].get("mic"), old.get("mic"))
                         if w and pick_mic(w, webcam, inputs)[0]), old.get("mic") or "webcam")
        name, mid = pick_mic(want, webcam, inputs)
        mics[k] = {"want": want, "name": name, "id": mid}
    return {"capture": capture, "webcam": webcam, "ids": ids, "capture_audio": cap_audio,
            "capture_audio_id": inputs.get(cap_audio, ""), "mics": mics, "videos": vids, "inputs": list(inputs)}


def defaults(a, old):
    drive = "D:\\" if os.path.isdir("D:\\") else os.path.join(os.path.expanduser("~"), "Videos") + "\\"

    def remembered(key, fallback):   # a folder from settings.json, if its drive exists on this PC
        v = old.get(key) or ""
        return v if v and os.path.isdir(os.path.splitdrive(v)[0] + "\\") else fallback
    return {"setups": old.get("setups") or "2,3",
            "rec_dir": remembered("rec_dir", drive + "Recordings"),
            "clean_dir": remembered("clean_dir", drive + "Clean_Gameplay"),
            "brand": old.get("brand") or "ADVANCE OBS",
            "youtube": old.get("youtube_channel") or "", "youtube_name": old.get("youtube_name") or "",
            "kick_channel": old.get("kick_channel") or "", "instagram": old.get("instagram") or "",
            "live_chat": old.get("live_chat", True) is not False, "default_setup": old.get("default_setup") or "",
            "stream_to": old.get("stream_to") or ",".join(x for x in PLATFORMS if old.get(x) is not False),
            "youtube_server": old.get("youtube_server") or YT_SERVER,
            "kick_server": old.get("kick_server") or KICK_SERVER,
            "youtube_chat": old.get("live_chat_youtube", old.get("live_chat", True)) is not False,
            "kick_chat": old.get("live_chat_kick", old.get("live_chat", True)) is not False}


def probe(a, old):
    """What this PC has + the installer's defaults, as JSON for installer.ps1. Changes nothing."""
    obs_exe, obs_ver = find_obs()
    gpus = gpu_names()
    stream_kind, clean_kind = pick_encoders(gpus)
    size, mon_id = main_monitor()
    cfg = os.path.join(os.environ.get("APPDATA", ""), "obs-studio")
    chosen = setup_keys(a.setups or old.get("setups") or "2,3") or ["ps5", "pc"]
    dev = resolve_devices(a, old, chosen)
    out = {
        "python": sys.version.split()[0], "pythonw": find_pythonw(), "tkinter": has_tkinter(),
        "sandbox": bool(appdata_sandbox()),
        "obs": {"exe": obs_exe or "", "version": obs_ver or "", "running": obs_running(),
                "configured": os.path.isdir(os.path.join(cfg, "basic")),
                "has_setup": {k: os.path.isfile(os.path.join(cfg, "basic", "scenes", SETUPS[k]["dir"] + ".json"))
                              for k in ORDER}},
        "plugins": {n: ("installed" if obs_exe and plugin_installed(n, obs_exe) else "zip" if plugin_zip(n)
                        else "download" if n in PLUGIN_FILES else "missing") for n in PLUGIN_PAGES},
        "plugin_pages": PLUGIN_PAGES,
        "ffmpeg": bool(shutil.which("ffmpeg") and shutil.which("ffprobe")),
        "gpus": gpus, "stream_encoder": stream_kind, "clean_encoder": clean_kind,
        "monitor": {"size": list(size or ()), "canvas": list(pc_canvas(size))},
        "d_drive": os.path.isdir("D:\\"),
        "admin_tasks": admin_tasks(),
        "videos": dev["videos"], "audio_inputs": dev["inputs"],
        "defaults": dict(defaults(a, old), capture=dev["capture"], webcam=dev["webcam"],
                         capture_audio=dev["capture_audio"],
                         mic={k: (v["name"] or "") for k, v in dev["mics"].items()},
                         mic_want={k: v["want"] for k, v in dev["mics"].items()}),
        "kick_key_set": any((o.get("stream_key") or "") for p in load_json(os.path.join(
            cfg, "plugin_config", "aitum-multistream", "config.json")).get("profiles", [])
            for o in p.get("outputs", []) if o.get("name") == "Kick"),
        "youtube_key_set": any(load_json(os.path.join(cfg, "basic", "profiles", SETUPS[k]["dir"], "service.json"))
                               .get("settings", {}).get("key") for k in ORDER),
        "youtube_connected": {k: "RefreshToken=" in (read_text(os.path.join(cfg, "basic", "profiles", SETUPS[k]["dir"],
                                                                             "basic.ini"))[0] if os.path.isfile(
            os.path.join(cfg, "basic", "profiles", SETUPS[k]["dir"], "basic.ini")) else "") for k in ORDER},
    }
    print(json.dumps(out))      # plain ASCII: any console code page reads it
    return 0


# ------------------------------------------------------------------------------------------ main
def main():
    ap = argparse.ArgumentParser(description="Advance OBS installer")
    ap.add_argument("--setups")
    ap.add_argument("--rec-dir")
    ap.add_argument("--clean-dir")
    ap.add_argument("--capture")
    ap.add_argument("--webcam")
    ap.add_argument("--mic")
    for k in ORDER:
        ap.add_argument("--mic-" + k, dest="mic_" + k)
    ap.add_argument("--brand")
    ap.add_argument("--youtube")
    ap.add_argument("--youtube-name")
    ap.add_argument("--kick-channel")
    ap.add_argument("--instagram")
    ap.add_argument("--live-chat", choices=["on", "off"])
    ap.add_argument("--youtube-chat", choices=["on", "off"])
    ap.add_argument("--kick-chat", choices=["on", "off"])
    ap.add_argument("--stream-to")
    ap.add_argument("--youtube-server")
    ap.add_argument("--kick-server")
    ap.add_argument("--allow-no-card", action="store_true")
    ap.add_argument("--key-file")
    ap.add_argument("--default")
    ap.add_argument("--no-shortcuts", action="store_true")
    ap.add_argument("--no-admin", action="store_true")
    ap.add_argument("--yes", action="store_true")
    ap.add_argument("--probe", action="store_true")
    ap.add_argument("--obs-config")
    ap.add_argument("--log")
    ap.add_argument("--kick-key-file")
    a = ap.parse_args()
    auto = a.yes
    # stream keys: never printed, not passed on to other programs
    kick_key = os.environ.pop("AO_KICK_KEY", "").strip()
    yt_key = os.environ.pop("AO_YT_KEY", "").strip()
    if a.key_file:
        try:
            with open(a.key_file, encoding="utf-8-sig") as f:
                kf = json.load(f)
            kick_key = (kf.get("kick") or "").strip() or kick_key
            yt_key = (kf.get("youtube") or "").strip() or yt_key
        except (OSError, ValueError, AttributeError):
            pass
        finally:
            try:
                os.remove(a.key_file)
            except OSError:
                pass
    if a.kick_key_file:
        try:
            with open(a.kick_key_file, encoding="utf-8-sig") as f:
                kick_key = f.read().strip() or kick_key
        except OSError:
            pass
        finally:
            try:
                os.remove(a.kick_key_file)
            except OSError:
                pass
    old = load_json(SETTINGS)   # answers from the last install are the defaults
    if a.probe:
        return probe(a, old)

    say("=" * 74)
    say("  ADVANCE OBS - installer")
    say("=" * 74)
    say("\n1) Checking what is needed\n")
    problems = 0
    if os.name != "nt":
        warn("Windows only.")
        return 1
    if sys.version_info < (3, 9):
        warn("Python 3.9 or newer is needed (you have %s)." % sys.version.split()[0])
        return 1
    sandbox = None if a.obs_config else appdata_sandbox()
    if sandbox:
        warn("This installer was started from inside an app's sandbox (%s)." % os.path.basename(sandbox))
        say("         Windows would save the OBS setup in that app's private copy of AppData, and OBS opened")
        say("         from the desktop would show an empty 'Untitled' setup. Nothing was changed.")
        say("         Fix: double-click Install.bat yourself in File Explorer.")
        say("         (Automation: start it with WMI Win32_Process Create, so it runs outside the sandbox.)")
        return 1
    if has_tkinter():
        ok("Python %s (with tkinter for the popups)" % sys.version.split()[0])
    else:
        warn("Python has no tkinter. Reinstall Python from python.org with 'tcl/tk and IDLE' ticked.")
        problems += 1
    pythonw = find_pythonw()
    if not pythonw:
        warn("pythonw.exe not found next to %s" % sys.executable)
        problems += 1

    obs_exe, obs_ver = find_obs()
    if not obs_exe:
        warn("OBS Studio is not installed. Install it (winget install OBSProject.OBSStudio, or https://obsproject.com),"
             " then run this again.")
        return 1
    major = obs_major(obs_ver)
    if major and major < 30:
        warn("OBS %s is too old, 30 or newer is needed (winget upgrade OBSProject.OBSStudio)." % obs_ver)
        return 1
    ok("OBS Studio %s  (%s)" % (obs_ver or "?", obs_exe))
    if major and major < OBS_PLUGIN_MAJOR:
        warn("OBS %s: the plugins here are the OBS %d builds. Update OBS (winget upgrade OBSProject.OBSStudio), "
             "then run this again." % (obs_ver, OBS_PLUGIN_MAJOR))
        problems += 1

    cfg = a.obs_config or os.path.join(os.environ["APPDATA"], "obs-studio")
    # OBS 31+ keeps your own settings in user.ini, older OBS in global.ini
    upath = os.path.join(cfg, "user.ini" if major >= 31 or not major else "global.ini")
    if not a.obs_config:
        while obs_running():
            warn("OBS is open. Close OBS completely (also from the tray), then press Enter.")
            if auto:
                return 1
            input()
    if not os.path.isdir(os.path.join(cfg, "basic")):
        # a PC where OBS was never opened: make its settings folder now. FirstRun=true = OBS skips its
        # Auto-Configuration Wizard (this installer sets everything the wizard would)
        os.makedirs(os.path.join(cfg, "basic", "profiles"), exist_ok=True)
        if not os.path.isfile(upath):
            write_text(upath, "[General]\nFirstRun=true\n", bom=True)
        ok("fresh OBS settings folder made (OBS's first-start wizard is skipped)")
    os.makedirs(os.path.join(cfg, "basic", "profiles"), exist_ok=True)
    os.makedirs(os.path.join(cfg, "basic", "scenes"), exist_ok=True)

    for name, need in (("source-record", "clean gameplay recording"), ("aitum-multistream", "Kick next to YouTube")):
        if plugin_installed(name, obs_exe):
            ok("plugin %s" % name)
        elif install_plugin_zip(name, obs_exe):
            ok("plugin %s installed from the Prerequisites folder" % name)
        else:
            say("   downloading plugin %s (%s) from its GitHub release ..." % (name, PLUGIN_FILES[name][2]))
            if download_plugin(name) and install_plugin_zip(name, obs_exe):
                ok("plugin %s downloaded (checksum OK) and installed" % name)
            else:
                warn("plugin %s is missing (needed for %s). Install it: %s" % (name, need, PLUGIN_PAGES[name]))
                problems += name == "source-record"
    if shutil.which("ffmpeg") and shutil.which("ffprobe"):
        ok("ffmpeg (adds the outro to recordings you stop by hand)")
    else:
        warn("ffmpeg not found (optional: adds the outro to recordings you stop by hand). "
             "Install: winget install Gyan.FFmpeg")

    gpus = gpu_names()
    stream_kind, clean_kind = pick_encoders(gpus)
    ok("GPU: %s -> stream/record encoder %s, clean gameplay encoder %s"
       % (", ".join(gpus) or "unknown", stream_kind.upper(), clean_kind.upper()))
    size, mon_id = main_monitor()
    pc_w, pc_h = pc_canvas(size)
    ok("main monitor %s -> PC Game records at %dx%d, streams at 1080p" % (
        "%dx%d" % size if size else "unknown", pc_w, pc_h))
    for t in ("collection_ps5.json", "collection_pc.json", "basic.ini", "service.json"):
        if not os.path.isfile(os.path.join(TPL, t)):
            warn("obs-templates\\%s is missing - copy the whole Advance OBS folder again." % t)
            return 1
    if problems:
        say("\n  Fix the [!!] lines above for everything to work. You can install now and fix them later.")

    # ---- choices
    say("\n2) Your choices (press Enter to keep the value in [brackets])\n")
    for i, k in enumerate(ORDER, 1):
        say("   %d = %-9s %s" % (i, SETUPS[k]["title"], SETUPS[k]["what"]))
    say("   One main PC for PS5 + PC games = 2,3     The stream laptop of a 2-PC setup = 1")
    dflt = defaults(a, old)
    chosen = setup_keys(a.setups or ask("   Which setups on THIS PC?", dflt["setups"], auto))
    if not chosen:
        warn("no setup chosen")
        return 1

    rec_dir = os.path.abspath(a.rec_dir or ask("   Folder for OBS recordings (camera + mic)", dflt["rec_dir"], auto))
    clean_dir = os.path.abspath(a.clean_dir or ask("   Folder for clean gameplay (no cam/mic)", dflt["clean_dir"], auto))
    for d in (rec_dir, clean_dir):
        try:
            os.makedirs(d, exist_ok=True)
        except OSError as e:
            warn("could not create %s: %s" % (d, e))

    brand = a.brand or ask("   Your channel name (shown on the popups)", dflt["brand"], auto)
    youtube = a.youtube if a.youtube is not None else ask(
        "   Your YouTube channel (@handle or UC... id, Enter = skip)", dflt["youtube"] or "-", auto)
    youtube = "" if youtube.strip() in ("-", "") else yt_channel(youtube)
    kick_ch = a.kick_channel if a.kick_channel is not None else ask(
        "   Your Kick channel name, for the Live Chat dock (Enter = skip)", dflt["kick_channel"] or "-", auto)
    kick_ch = "" if kick_ch.strip() in ("-", "") else kick_slug(kick_ch)
    yt_name = (a.youtube_name if a.youtube_name is not None else dflt["youtube_name"]).strip()
    if not yt_name and youtube.startswith("@"):
        yt_name = youtube[1:]
    insta = (a.instagram if a.instagram is not None else dflt["instagram"]).strip().lstrip("@")
    stream_to = platforms_of(a.stream_to if a.stream_to is not None else dflt["stream_to"])
    use_yt, use_kick = "youtube" in stream_to, "kick" in stream_to
    yt_server = (a.youtube_server or dflt["youtube_server"]).strip()
    kick_server = (a.kick_server or dflt["kick_server"]).strip()
    # names on the stream below the cam ("Socials Row"): only the platforms you use
    socials = {"ig": insta, "yt": yt_name if use_yt else "", "kick": kick_ch if use_kick else ""}
    chat_all = {"on": True, "off": False}.get(a.live_chat or "")
    yt_chat = use_yt and ({"on": True, "off": False}.get(a.youtube_chat or "", chat_all)
                          if (a.youtube_chat or a.live_chat) else dflt["youtube_chat"])
    kick_chat = use_kick and ({"on": True, "off": False}.get(a.kick_chat or "", chat_all)
                              if (a.kick_chat or a.live_chat) else dflt["kick_chat"])
    live_chat = bool(yt_chat or kick_chat)
    say("   Going live on: %s" % (" + ".join({"youtube": "YouTube", "kick": "Kick"}[x] for x in stream_to)
                                   or "nothing (recording only)"))

    # ---- devices
    dev = resolve_devices(a, old, chosen)
    needs_card = any(SETUPS[k]["game"] == "capture" for k in chosen)
    for label, name in (("capture card", a.capture), ("webcam", a.webcam)):
        if name and name not in dev["ids"] and not (label == "capture card" and needs_card and not a.allow_no_card):
            warn("%s '%s' is not plugged in right now - pick it later in OBS" % (label, name))
    if needs_card:
        if dev["capture"] and dev["capture"] in dev["ids"]:     # found AND plugged in right now
            ok("capture card: %s   (game sound: %s)" % (dev["capture"], dev["capture_audio"] or
                                                       "not found - pick it in OBS: double-click 'Game Audio'"))
            if re.search(r"usb ?2", dev["capture"], re.I):
                warn("the card runs in USB 2 mode (max 1080p50). Plug it into a blue USB 3 port on the back"
                     " of the PC, with a USB 3 cable, for 1080p60.")
        elif a.allow_no_card:
            warn("no capture card found (is it plugged in?). Pick it later in OBS: double-click 'Capture Card'.")
        else:
            warn("no capture card found, so the %s setup can not be made. Plug the card in (USB 3 port on the"
                 " back of the PC, no hub), then install again - or install without %s. Nothing was changed."
                 % (" / ".join(SETUPS[k]["title"] for k in chosen if SETUPS[k]["game"] == "capture"),
                    "it" if sum(SETUPS[k]["game"] == "capture" for k in chosen) == 1 else "them"))
            return 1
    if dev["webcam"]:
        ok("webcam: %s" % dev["webcam"])
    else:
        warn("no webcam found - the webcam is hidden in the Game scene")
    for k in chosen:
        m = dev["mics"][k]
        if m["name"]:
            ok("mic (%s): %s  (Game scene only; no mic on Intro / Outro / Break)" % (SETUPS[k]["title"], m["name"]))
        else:
            warn("mic '%s' (%s) not found - using the Windows default mic. Change it in OBS: double-click 'Mic'."
                 % (m["want"], SETUPS[k]["title"]))

    # ---- intro / outro videos
    intro, outro = find_video("Intro"), find_video("Outro")
    if not intro:
        intro = make_placeholder("Intro", brand, 4)
    if not outro:
        outro = make_placeholder("Outro", brand, 6)
    ok("intro video: %s" % (intro or "none (the Intro scene is skipped after 3 s)"))
    ok("outro video: %s" % (outro or "none (stops 3 s after you end)"))

    # ---- write
    say("\n3) Writing the OBS setup\n")
    stamp = datetime.datetime.now().strftime("%Y-%m-%d_%H-%M-%S")
    backup = os.path.join(cfg, "advance_obs_backups", stamp)

    def save_old(path):
        if os.path.exists(path):
            dst = os.path.join(backup, os.path.relpath(path, cfg))
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            (shutil.copytree if os.path.isdir(path) else shutil.copy2)(path, dst)

    # OBS's dock layout (user.ini), used below for profiles with a YouTube login
    user_layout = ini_get(read_text(upath)[0], "BasicWindow", "DockState") if os.path.isfile(upath) else ""
    # Kick keys already in OBS (Aitum output per profile): kept, or moved to Settings > Stream for Kick alone
    apath = os.path.join(cfg, "plugin_config", "aitum-multistream", "config.json")
    prev_kick = {p.get("name"): o.get("stream_key") for p in load_json(apath).get("profiles", [])
                 for o in p.get("outputs", []) if o.get("name") == "Kick" and o.get("stream_key")}
    kick_main = use_kick and not use_yt          # Kick alone = OBS's own stream goes to Kick

    for k in chosen:
        st = SETUPS[k]
        canvas = (pc_w, pc_h) if st["game"] == "pc" else (1920, 1080)   # PS5 / card: 1080p = the card's max
        pdir = os.path.join(cfg, "basic", "profiles", st["dir"])
        save_old(pdir)
        ini, s_set, r_set, svc = build_profile(st, rec_dir, stream_kind, canvas)
        os.makedirs(pdir, exist_ok=True)
        spath = os.path.join(pdir, "service.json")
        cur_svc = load_json(spath)
        if kick_main:
            # Kick only: OBS's own stream (Settings > Stream) goes to Kick, at Kick's max bitrate
            old_key = (cur_svc.get("settings") or {}).get("key") if cur_svc.get("type") == "rtmp_custom" else ""
            new_svc = {"type": "rtmp_custom", "settings": {
                "server": kick_server, "key": kick_key or prev_kick.get(st["title"]) or old_key or "",
                "use_auth": False, "bwtest": False}}
            s_set = dict(s_set, bitrate=min(KICK_MAX_KBPS, s_set["bitrate"]))
            ini = ini_set(ini, "SimpleOutput", "VBitrate", str(s_set["bitrate"]))
        else:
            # YouTube (also when nothing is ticked: ready for Connect Account). An existing YouTube service
            # is kept as it is (a connected account), only the server and a new key are set.
            yt_svc = cur_svc.get("type") == "rtmp_common" and \
                str((cur_svc.get("settings") or {}).get("service", "")).startswith("YouTube")
            new_svc = cur_svc if yt_svc else svc
            new_svc.setdefault("settings", {})["server"] = yt_server
            if yt_key:
                new_svc["settings"]["key"] = yt_key
        write_json(spath, new_svc)
        if kick_main or not os.path.isfile(os.path.join(pdir, "basic.ini")):
            write_text(os.path.join(pdir, "basic.ini"), ini, bom=True)
        else:
            # re-install: keep the [YouTube]/[Auth] login lines of the existing profile
            cur, bom = read_text(os.path.join(pdir, "basic.ini"))
            keep = {}
            for sec in ("YouTube", "Auth"):
                s0, e0 = ini_find(cur.splitlines(), sec)
                if s0 is not None:
                    keep[sec] = cur.splitlines()[s0 + 1:e0]
            for sec, lines in keep.items():
                for l in lines:
                    if "=" in l:
                        ini = ini_set(ini, sec, *l.split("=", 1))
            # a YouTube login keeps its own copy of the dock layout ([<service>] DockState, e.g.
            # [YouTube - RTMP]) and OBS restores it at start. Without it OBS pops its own YouTube chat up
            # again, so keep it (or start from user.ini's layout) with the docks Live Chat replaces hidden.
            svc_type = next((l.split("=", 1)[1].strip() for l in keep.get("Auth", []) if l.startswith("Type=")), "")
            if svc_type.startswith("YouTube"):
                layout = ini_get(cur, svc_type, "DockState") or user_layout
                if layout:
                    ini = ini_set(ini, svc_type, "DockState", hide_docks(layout, HIDE_DOCKS)[0])
            write_text(os.path.join(pdir, "basic.ini"), ini, bom=True)
        write_json(os.path.join(pdir, "streamEncoder.json"), s_set)
        write_json(os.path.join(pdir, "recordEncoder.json"), r_set)
        devices = dict(dev, mic_id=dev["mics"][k]["id"], monitor_id=mon_id)
        col = build_collection(st, {"intro": intro, "outro": outro, "clean": clean_dir, "socials": socials},
                               devices, clean_kind, stream_kind, canvas)
        cpath = os.path.join(cfg, "basic", "scenes", st["dir"] + ".json")
        save_old(cpath)
        write_json(cpath, col)
        ok("setup '%s': profile + scenes (%dx%d, %s %d kbps, recording CQP %s)" % (
            st["title"], canvas[0], canvas[1], "Kick" if kick_main else "YouTube", s_set["bitrate"],
            r_set.get("cqp", r_set.get("crf"))))

    # OBS's own settings: OBS above other programs (no dropped frames when a game loads the CPU), and
    # Windows must not turn other sounds down while OBS captures audio
    gl = os.path.join(cfg, "global.ini")
    save_old(gl)
    gtxt, gbom = read_text(gl) if os.path.isfile(gl) else ("", True)
    gtxt = ini_set(gtxt, "General", "ProcessPriority", "AboveNormal")
    gtxt = ini_set(gtxt, "Audio", "DisableAudioDucking", "true")
    write_text(gl, gtxt, bom=gbom)
    ok("OBS priority Above normal, Windows audio ducking off")

    # WebSocket (the popups, the Stop-with-Outro helper and the Live Chat server talk to OBS through it)
    wpath = os.path.join(cfg, "plugin_config", "obs-websocket", "config.json")
    save_old(wpath)
    ws = load_json(wpath)
    ws.setdefault("alerts_enabled", False)
    ws["auth_required"] = True
    ws["first_load"] = False
    ws["server_enabled"] = True
    ws.setdefault("server_port", 4455)
    if not ws.get("server_password"):
        ws["server_password"] = secrets.token_urlsafe(12)
    write_json(wpath, ws)
    ok("OBS WebSocket server on (port %s, password kept private on this PC)" % ws["server_port"])

    # the old "End Stream" dock is gone (OBS's own Stop button plays the Outro now); its page held the
    # WebSocket password, so an old copy is removed
    old_end_dock = os.path.join(HERE, "Intro-Outro", "end_stream_dock.html")
    if os.path.isfile(old_end_dock) and not a.obs_config:
        os.remove(old_end_dock)

    # Aitum Multistream: a Kick output next to YouTube for each setup (its own encode at Kick's max; the key
    # stays). No Kick, or Kick alone (then it is OBS's own stream): no Kick output.
    save_old(apath)
    ac = load_json(apath)
    profiles = ac.setdefault("profiles", [])
    for k in chosen:
        title = SETUPS[k]["title"]
        prof = next((p for p in profiles if p.get("name") == title), None)
        if prof is None:
            prof = {"name": title, "outputs": []}
            profiles.append(prof)
        outs = prof.setdefault("outputs", [])
        prof.pop("video_encoder_description0", None)
        if not (use_yt and use_kick):
            prof["outputs"] = [o for o in outs if o.get("name") != "Kick"]
            continue
        kick = next((o for o in outs if o.get("name") == "Kick"), None)
        fresh = kick_output(stream_kind)
        fresh["stream_server"] = kick_server
        if kick is None:
            outs.append(fresh)
            kick = fresh
        else:
            for key in ("stream_server", "advanced", "video_encoder", "video_encoder_settings", "audio_encoder",
                        "audio_encoder_settings", "audio_track", "scale", "frame_rate_divisor", "scale_type"):
                kick[key] = fresh[key]
        if kick_key:
            kick["stream_key"] = kick_key
    write_json(apath, ac)
    titles = [SETUPS[k]["title"] for k in chosen]
    if use_yt and use_kick:
        have_key = all(any((o.get("stream_key") or "") for o in p.get("outputs", []) if o.get("name") == "Kick")
                       for p in profiles if p.get("name") in titles)
        ok("Kick: Aitum Multistream output, %d kbps own encode in every setup; Kick key %s" % (
            min(KICK_MAX_KBPS, ENC[stream_kind][1]["bitrate"]),
            "saved" if have_key else "NOT set yet (paste it in the Aitum dock, or in the installer window)"))
    elif kick_main:
        have_key = all(load_json(os.path.join(cfg, "basic", "profiles", SETUPS[k]["dir"], "service.json"))
                       .get("settings", {}).get("key") for k in chosen)
        ok("Kick: OBS's own stream (Settings > Stream > Custom, %s); Kick key %s" % (
            kick_server, "saved" if have_key else "NOT set yet (OBS: Settings > Stream > Stream Key)"))
    else:
        have_key = True
        ok("Kick: off (no Kick output)")
    if use_yt:
        yt_has_key = all(load_json(os.path.join(cfg, "basic", "profiles", SETUPS[k]["dir"], "service.json"))
                         .get("settings", {}).get("key") for k in chosen)
        ok("YouTube: OBS's own stream (%s); %s" % (yt_server, "stream key saved" if yt_has_key else
                                                    "Connect Account in OBS (Settings > Stream)"))
    else:
        yt_has_key = True
        ok("YouTube: off")

    # user.ini (OBS 31+) or global.ini: the docks + which setup OBS opens with
    save_old(upath)
    gtxt, gbom = read_text(upath) if os.path.isfile(upath) else ("", True)
    if not ini_get(gtxt, "General", "FirstRun"):
        gtxt = ini_set(gtxt, "General", "FirstRun", "true")      # no first-start wizard
    try:
        docks = json.loads(ini_get(gtxt, "BasicWindow", "ExtraBrowserDocks") or "[]")
    except ValueError:
        docks = []
    old_chat = next((x for x in docks if x.get("title") == "Live Chat"), None)
    docks = [x for x in docks if x.get("title") not in ("End Stream", "Live Chat")]   # End Stream: old dock
    # Live Chat: YouTube chat + Kick chat. The dock opens a local file that waits for
    # Live-Chat\chat_server.py (started by intro_outro_controls.lua) and then loads http://localhost:53691.
    # Without your channels it shows how to add them (and how to hide the dock).
    if live_chat:
        docks.append({"title": "Live Chat", "url": page_url("Live-Chat", "live_chat_dock.html"),
                      "uuid": (old_chat or {}).get("uuid") or uuid.uuid4().hex})
    gtxt = ini_set(gtxt, "BasicWindow", "ExtraBrowserDocks", json.dumps(docks))
    # the Live Chat dock replaces OBS's YouTube Live Control Panel + YouTube chat docks: hide them
    # (the profile's own [YouTube - ...] DockState copy is not kept by this installer, so user.ini wins)
    ds = ini_get(gtxt, "BasicWindow", "DockState")
    if ds:
        ds2, hid = hide_docks(ds, HIDE_DOCKS)
        if hid:
            gtxt = ini_set(gtxt, "BasicWindow", "DockState", ds2)
            ok("hidden: OBS's %s (Live Chat replaces it; Docks menu shows it again)"
               % " + ".join({"youtubeLiveControlPanel": "YouTube Live Control Panel",
                             "ytChat": "YouTube chat"}[n] for n in hid))
    # Stop Streaming / Stop Recording play the Outro first: OBS must ask "Stop Stream?" so that
    # Intro-Outro\stop_with_outro.py can answer "No" and start the Outro (it stops when the Outro ends)
    for key in ("WarnBeforeStoppingStream", "WarnBeforeStoppingRecord"):
        gtxt = ini_set(gtxt, "BasicWindow", key, "true")
    ok("Stop Streaming / Stop Recording play the Outro first, then stop by themselves")
    first = {"1": "god", "2": "ps5", "3": "pc"}.get(a.default or "", a.default or "")
    first = setup_keys(first)[0] if setup_keys(first) else ""
    first = first if first in chosen else chosen[0]
    st = SETUPS[first]
    for key, val in (("Profile", st["title"]), ("ProfileDir", st["dir"]),
                     ("SceneCollection", st["title"]), ("SceneCollectionFile", st["dir"] + ".json")):
        gtxt = ini_set(gtxt, "Basic", key, val)
    write_text(upath, gtxt, bom=gbom)
    parts = [n for n, on in (("YouTube", yt_chat), ("Kick", kick_chat)) if on]
    if not live_chat:
        ok("Live Chat dock: off (tick a chat in the installer to bring it back); OBS opens with '%s'" % st["title"])
    else:
        miss = [n for n, on, ch in (("YouTube channel", yt_chat, youtube), ("Kick channel", kick_chat, kick_ch))
                if on and not ch]
        ok("Live Chat dock: %s chat%s; OBS opens with '%s'" % (
            " + ".join(parts), (" - it shows how to add your " + " + ".join(miss)) if miss else
            ", shows by itself when you go live", st["title"]))

    # settings.json for the scripts
    if a.obs_config:
        ok("test run: settings.json not changed")
    else:
        new = dict(old)
        new.update({"brand": brand, "youtube_channel": youtube, "python": pythonw,
                    "setups": ",".join(str(ORDER.index(k) + 1) for k in chosen),
                    "rec_dir": rec_dir, "clean_dir": clean_dir, "mic": a.mic or old.get("mic") or "webcam",
                    "kick_channel": kick_ch, "instagram": insta, "youtube_name": yt_name,
                    "live_chat": live_chat, "live_chat_youtube": bool(yt_chat), "live_chat_kick": bool(kick_chat),
                    "youtube": use_yt, "kick": use_kick, "stream_to": ",".join(stream_to) or "none",
                    "youtube_server": yt_server, "kick_server": kick_server, "default_setup": first})
        for k in chosen:
            new["mic_" + k] = dev["mics"][k]["name"] if dev["mics"][k]["name"] and dev["mics"][k]["want"].lower() \
                not in ("webcam", "default") else dev["mics"][k]["want"]
        write_text(SETTINGS, json.dumps(new, indent=2, ensure_ascii=False) + "\n")
        ok("settings.json (channel names, folders, mics, Python)")

    # OBS as administrator (2026-12-17): games set to "Run as administrator" (God of War, RE9, ...) can only
    # be grabbed by Game Capture from an admin OBS. Task Scheduler tasks "\Advance OBS\<setup>" open it as
    # admin with no prompt; Windows asks once now (Setup-OBS-Admin.ps1).
    admin_ok = False
    if not a.no_admin and not a.obs_config:
        titles = ",".join(SETUPS[k]["title"] for k in chosen)
        say("   OBS as administrator: Windows asks once now, click Yes ...")
        ps("powershell.exe -NoProfile -ExecutionPolicy Bypass -File $env:AO_PS1 -Setups $env:AO_T -Obs $env:AO_EXE",
           {"AO_PS1": os.path.join(HERE, "Intro-Outro", "Setup-OBS-Admin.ps1"), "AO_T": titles, "AO_EXE": obs_exe},
           timeout=300)
        q = admin_tasks()
        admin_ok = all(SETUPS[k]["title"] in q for k in chosen)
        if admin_ok:
            ok("OBS opens as administrator (Game Capture grabs admin games too); tasks in Task Scheduler > Advance OBS")
        else:
            warn("OBS as administrator not set up (Windows' question refused?). Games set to 'Run as administrator'"
                 " show only through Display Capture. Again: Intro-Outro\\Setup-OBS-Admin.ps1")

    # desktop shortcuts: one icon per setup (through open_obs.pyw = the admin task, no prompt)
    if not a.no_shortcuts and not a.obs_config:
        launcher = os.path.join(HERE, "Intro-Outro", "open_obs.pyw")
        for k in chosen:
            st = SETUPS[k]
            if admin_ok and os.path.isfile(pythonw):
                env = {"AO_T": st["title"], "AO_EXE": obs_exe, "AO_TARGET": pythonw, "AO_DIR": HERE,
                       "AO_ARGS": '-I "%s" "%s"' % (launcher, st["title"])}
            else:
                env = {"AO_T": st["title"], "AO_EXE": obs_exe, "AO_TARGET": obs_exe, "AO_DIR": os.path.dirname(obs_exe),
                       "AO_ARGS": '--profile "%s" --collection "%s"' % (st["title"], st["title"])}
            r = ps("$d=[Environment]::GetFolderPath('Desktop'); $l=Join-Path $d ('OBS - ' + $env:AO_T + '.lnk');"
                   "$s=(New-Object -ComObject WScript.Shell).CreateShortcut($l); $s.TargetPath=$env:AO_TARGET;"
                   "$s.Arguments=$env:AO_ARGS; $s.WorkingDirectory=$env:AO_DIR;"
                   "$s.IconLocation=$env:AO_EXE + ',0'; $s.Save(); $l", env)
            ok("desktop icon: %s" % (r[-1] if r else "OBS - " + st["title"]))

    if os.path.isdir(backup):
        ok("old files backed up to %s" % backup)

    say("\n4) Last steps (once)\n")
    say("   a) Open OBS with a desktop icon 'OBS - <setup>'.")
    if use_yt and not yt_has_key:
        say("   b) Settings > Stream > Connect Account (YouTube).   (once per setup)")
    if not have_key:
        say("   c) Kick: " + ("Settings > Stream > Stream Key: paste your Kick stream key." if kick_main else
                              "Docks > Aitum Multistream > Kick (gear) > paste your Kick stream key."))
    if os.path.isfile(os.path.join(HERE, "Kick-Sync", "kick_tokens.json")):
        say("   d) Kick title sync: already connected (login files are in Kick-Sync).")
    else:
        say("   d) Kick/Twitch title sync (optional): Kick-Sync\\Setup-Kick-Sync.bat (see README).")
    if needs_card:
        say("   e) PS5: Settings > System > HDMI: HDCP OFF, Video Output 1080p, HDR off, RGB Range Full.")
        say("      No picture? Double-click 'Capture Card' in OBS and pick your card.")
    say("\nDone. Start Streaming = Intro > game > %s live + 'Stream + pure gameplay, or only stream?'." % (
        " + ".join({"youtube": "YouTube", "kick": "Kick"}[x] for x in stream_to) or "(no platform)"))
    if live_chat:
        say("Live Chat dock (Docks > Live Chat) = %s chat." % " + ".join(parts))
    say("Stop Streaming / Stop Recording (or Ctrl+Alt+O) = Outro, then everything stops by itself.")
    return 0


class Tee:
    """--log: print to the console (if there is one) and to a file, line by line."""
    def __init__(self, path, stream):
        self.f, self.s = open(path, "w", encoding="utf-8"), stream

    def write(self, x):
        self.f.write(x)
        self.f.flush()
        try:
            if self.s:
                self.s.write(x)
        except Exception:
            pass

    def flush(self):
        self.f.flush()


if __name__ == "__main__":
    log = sys.argv[sys.argv.index("--log") + 1] if "--log" in sys.argv[:-1] else ""
    if log:
        sys.stdout = Tee(log, sys.stdout)
    rc = 1
    try:
        rc = main()
    except KeyboardInterrupt:
        say("\nStopped.")
    except SystemExit as e:
        rc = e.code if isinstance(e.code, int) else 1
    except Exception:
        import traceback
        warn("the installer stopped with an error:")
        say(traceback.format_exc())
    if log:
        say("EXITCODE=%d" % (rc or 0))
    sys.exit(rc or 0)
