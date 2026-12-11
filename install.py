"""Advance OBS installer - sets up OBS Studio for one, two or all three setups:

  god  GOD MODE  - 2 PCs. This PC only streams + records. The gaming PC plays at full speed
                   (4K120); a passthrough capture card / HDMI splitter sends a copy into this PC.
  ps5  PS5       - PS5 -> capture card -> this PC (the card's HDMI OUT goes to your TV/monitor).
  pc   PC GAME   - games on this PC, captured directly (Game Capture). No capture card.

Every setup gets the same features (Intro on start, Outro + auto stop, YouTube + Kick together,
"Stream + pure gameplay, or only stream?", "Camera + mic or pure gameplay?", Stop Streaming /
Stop Recording play the Outro first, Live Chat dock (YouTube + Kick chat), Ctrl+Alt+O).

Run Install.bat (it starts this file). Options, all optional:
  --setups ps5,pc         which setups (default: asks)
  --rec-dir  D:\\YT        OBS recordings (camera + mic)
  --clean-dir D:\\Clean_Gameplay   clean gameplay files
  --capture "USB3 Video"  capture card name (default: found by itself)
  --webcam "Logi C270 HD WebCam"   webcam name (default: found by itself)
  --mic webcam            OBS mic (Game scene only): webcam = the webcam's own mic (default),
                          default = Windows' default mic, or a name, e.g. "Headset (JBL Live 770NC)"
  --brand "MY CHANNEL"    name shown on the popups      --youtube @handle   your YouTube channel
  --kick-channel NAME     your Kick channel name, for the "Live Chat" dock (YouTube + Kick chat)
  --default ps5           which setup OBS opens with   --no-shortcuts      no desktop icons
  --yes                   take every default, ask nothing
  --obs-config DIR        write to another OBS config folder (testing)
Only the Python standard library is used. Nothing is downloaded.
"""
import argparse, base64, datetime, glob, json, os, re, secrets, shutil, struct, subprocess, sys, urllib.parse, uuid

HERE = os.path.dirname(os.path.abspath(__file__))
TPL = os.path.join(HERE, "obs-templates")
SETTINGS = os.path.join(HERE, "settings.json")

SETUPS = {
    "god": {"title": "God Mode", "dir": "AO_God_Mode", "game": "capture",
            "what": "2-PC: this PC streams/records, the gaming PC plays at 4K120 (capture card fed by a splitter)"},
    "ps5": {"title": "PS5", "dir": "AO_PS5", "game": "capture",
            "what": "PS5 -> capture card -> this PC"},
    "pc": {"title": "PC Game", "dir": "AO_PC_Game", "game": "pc",
           "what": "games on this PC (Game Capture), no capture card"},
}
ORDER = ["god", "ps5", "pc"]

PLUGIN_PAGES = {
    "source-record": "https://obsproject.com/forum/resources/source-record.1285/",
    "aitum-multistream": "https://obsproject.com/forum/resources/aitum-multistream.1991/",
}
KICK_SERVER = "rtmps://fa723fc1b171.global-contribute.live-video.net/"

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


def ps(script, env=None):
    """Run a PowerShell snippet, return its output lines."""
    e = dict(os.environ, **(env or {}))
    try:
        r = subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", script],
                           capture_output=True, text=True, timeout=60, env=e)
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


def install_plugin_zip(name, obs_exe):
    """Offline plugin install: a '<name>*.zip' in Prerequisites\\ is unpacked into ProgramData\\obs-studio."""
    import zipfile
    zips = sorted(glob.glob(os.path.join(HERE, "Prerequisites", name + "*.zip")))
    if not zips:
        return False
    base = os.path.join(os.environ.get("ProgramData", r"C:\ProgramData"), "obs-studio")
    try:
        with zipfile.ZipFile(zips[-1]) as z:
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
        warn("could not install %s from %s: %s" % (name, os.path.basename(zips[-1]), e))
        return False
    return plugin_installed(name, obs_exe)


def find_pythonw():
    p = os.path.join(os.path.dirname(sys.executable), "pythonw.exe")
    return p if os.path.isfile(p) else ""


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


def capture_audio_inputs():
    return ps("Get-PnpDevice -PresentOnly -Class AudioEndpoint -Status OK -ErrorAction SilentlyContinue | "
              "Where-Object { $_.InstanceId -like '*{0.0.1.*' } | ForEach-Object { $_.FriendlyName }")


def mic_inputs():
    """{friendly name: OBS wasapi device_id} of the mics plugged in right now.
    OBS's id is the endpoint id, lower case: SWD\\MMDEVAPI\\{0.0.1.00000000}.{GUID} -> {0.0.1.00000000}.{guid}"""
    out = {}
    for line in ps("Get-PnpDevice -PresentOnly -Class AudioEndpoint -Status OK -ErrorAction SilentlyContinue | "
                   "Where-Object { $_.InstanceId -like '*{0.0.1.*' } | "
                   "ForEach-Object { $_.FriendlyName + '|' + $_.InstanceId }"):
        name, _, inst = line.partition("|")
        if name and inst:
            out.setdefault(name, inst.rsplit("\\", 1)[-1].lower())
    return out


def pick_mic(want, webcam, mics):
    """(name, device_id) for the OBS mic. want: 'webcam', 'default' or (part of) a mic's name."""
    want = (want or "webcam").strip()
    if want.lower() == "default":
        return "Windows default mic", "default"
    if want.lower() == "webcam":
        hit = next((n for n in mics if webcam and webcam.lower() in n.lower()), None)
    else:
        hit = next((n for n in mics if n.lower() == want.lower()), None) or \
              next((n for n in mics if want.lower() in n.lower()), None)
    return (hit, mics[hit]) if hit else (None, "default")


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


ENC = {   # OBS encoder id, stream settings, recording settings, Simple-mode name
    "nvenc": ("obs_nvenc_h264_tex",
              {"rate_control": "CBR", "bitrate": 8000, "preset2": "p5", "tune": "hq", "multipass": "qres",
               "profile": "high", "keyint_sec": 2, "bf": 2, "lookahead": False, "psycho_aq": True},
              {"rate_control": "CQP", "cqp": 18, "preset2": "p5", "tune": "hq", "multipass": "qres",
               "profile": "high", "keyint_sec": 2, "bf": 2, "psycho_aq": True}, "nvenc"),
    "amd": ("h264_texture_amf",
            {"rate_control": "CBR", "bitrate": 8000, "preset": "quality", "profile": "high", "keyint_sec": 2, "bf": 2},
            {"rate_control": "CQP", "cqp": 18, "preset": "quality", "profile": "high", "keyint_sec": 2, "bf": 2}, "amd"),
    "qsv": ("obs_qsv11_v2",
            {"rate_control": "CBR", "bitrate": 8000, "target_usage": "TU2", "profile": "high", "keyint_sec": 2,
             "bframes": 2},
            {"rate_control": "CQP", "cqp": 18, "target_usage": "TU2", "profile": "high", "keyint_sec": 2,
             "bframes": 2}, "qsv"),
    "x264": ("obs_x264",
             {"rate_control": "CBR", "bitrate": 6000, "preset": "veryfast", "profile": "high", "keyint_sec": 2},
             {"rate_control": "CRF", "crf": 20, "preset": "veryfast", "profile": "high", "keyint_sec": 2}, "x264"),
}


def clean_filter_settings(kind, clean_dir):
    s = {"record_mode": 3, "stream_mode": 0, "replay_buffer": False, "different_audio": False,
         "path": clean_dir.replace("\\", "/"), "filename_formatting": "%CCYY-%MM-%DD_%hh-%mm-%ss_clean",
         "rec_format": "hybrid_mp4", "encoder": kind, "audio_encoder": "ffmpeg_aac", "audio_bitrate": 192,
         "keyint_sec": 2, "profile": "high"}
    if kind == "qsv":
        s.update({"target_usage": "TU1", "rate_control": "CQP", "cqp": 16, "qpi": 16, "qpp": 16, "qpb": 16,
                  "latency": "normal", "bframes": 2, "bf": 2})
    elif kind == "nvenc":
        s.update({"rate_control": "CQP", "cqp": 18, "preset2": "p5", "tune": "hq", "multipass": "qres", "bf": 2})
    elif kind == "amd":
        s.update({"rate_control": "CQP", "cqp": 18, "preset": "quality", "bf": 2})
    else:
        s.update({"rate_control": "CRF", "crf": 18, "preset": "veryfast"})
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
def build_collection(setup, names, paths, devices, clean_kind):
    txt = open(os.path.join(TPL, "collection.json"), encoding="utf-8").read()
    rep = {"{{NAME}}": names["title"], "{{ROOT}}": HERE.replace("\\", "/"),
           "{{INTRO_VIDEO}}": paths["intro"].replace("\\", "/"), "{{OUTRO_VIDEO}}": paths["outro"].replace("\\", "/"),
           "{{CLEAN_DIR}}": paths["clean"].replace("\\", "/"),
           # "Live Subs" on the stream (Game scene, on the cam border): socials banner + sub counts in one line
           "{{LIVE_SUBS_URL}}": "file:///" + urllib.parse.quote(
               os.path.join(HERE, "Live-Chat", "live_subs.html").replace("\\", "/"), safe="/:") + "?socials=1",
           "{{WEBCAM_ID}}": dshow_id(devices["webcam"], devices["ids"].get(devices["webcam"], "")),
           "{{CAPTURE_ID}}": dshow_id(devices["capture"], devices["ids"].get(devices["capture"], "")),
           "{{CAPTURE_AUDIO_ID}}": dshow_id(devices["capture_audio"])}
    for k, v in rep.items():
        txt = txt.replace(k, json.dumps(v)[1:-1])
    d = json.loads(txt)
    src = {s["name"]: s for s in d["sources"]}
    card, game = src.get("Capture Card"), src.get("Game Capture")
    clean = clean_filter_settings(clean_kind, paths["clean"])
    remove = "Game Capture" if setup["game"] == "capture" else "Capture Card"
    keep = card if setup["game"] == "capture" else game
    # the "Clean Recording" filter sits on the game source of this setup
    flt = None
    for s in (card, game):
        for f in list(s.get("filters", [])):
            if f["id"] == "source_record_filter":
                flt = f
                s["filters"].remove(f)
    flt["settings"] = clean
    keep.setdefault("filters", []).append(flt)
    if setup["game"] == "capture":
        card["settings"]["use_custom_audio_device"] = bool(devices["capture_audio"])
    else:
        # PC games: game sound comes from Game Capture (so the clean file has it); Desktop Audio is
        # muted so the game is not heard twice on stream (unmute it for Discord/music if you want)
        game["settings"]["capture_audio"] = True
        d["DesktopAudioDevice1"]["muted"] = True
    # Mic only in the Game scene: no mic on Intro, Outro or Break. A global Mic/Aux channel is heard in
    # every scene, so it becomes a normal "Mic" source inside "Game" (OBS plays it only while Game is live).
    mic = d.pop("AuxAudioDevice1", None)
    if mic:
        mic["name"] = "Mic"
        mic["settings"]["device_id"] = devices.get("mic_id") or "default"
        d["sources"].append(mic)
        for s in d["sources"]:
            if s["id"] == "scene" and s["name"] == "Game":
                items = s["settings"]["items"]
                new_id = max([i["id"] for i in items] + [s["settings"].get("id_counter", 0)]) + 1
                item = json.loads(json.dumps(items[0]))   # same layout keys as the other items
                item.update({"name": "Mic", "source_uuid": mic["uuid"], "visible": True, "locked": False,
                             "id": new_id})
                items.append(item)
                s["settings"]["id_counter"] = new_id
    d["sources"] = [s for s in d["sources"] if s["name"] != remove]
    for s in d["sources"]:
        if s["id"] == "scene":
            items = [i for i in s["settings"]["items"] if i["name"] != remove]
            for i in items:
                if i["name"] == keep["name"]:
                    i["visible"] = True
            s["settings"]["items"] = items
    if not devices["webcam"]:
        for s in d["sources"]:
            if s["id"] == "scene" and s["name"] == "Game":
                for i in s["settings"]["items"]:
                    if i["name"] in ("Webcam", "Webcam Border"):
                        i["visible"] = False
    d["current_scene"] = d["current_program_scene"] = "Game"
    return d


def build_profile(setup, rec_dir, stream_kind):
    enc_id, s_set, r_set, simple = ENC[stream_kind]
    ini = open(os.path.join(TPL, "basic.ini"), encoding="utf-8").read()
    ini = ini.replace("{{NAME}}", setup["title"]).replace("{{REC_DIR}}", rec_dir.replace("\\", "/"))
    for k in ("Encoder", "RecEncoder"):
        ini = ini_set(ini, "AdvOut", k, enc_id)
    for k in ("StreamEncoder", "RecEncoder"):
        ini = ini_set(ini, "SimpleOutput", k, simple)
    if stream_kind == "x264":
        ini = ini_set(ini, "SimpleOutput", "VBitrate", "6000")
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


def aitum_profile(title, stream_kind):
    enc_id, s_set, _, _ = ENC[stream_kind]
    s = dict(s_set, bitrate=min(6000, s_set.get("bitrate", 6000)))
    return {"name": title, "outputs": [{
        "name": "Kick", "enabled": True, "stream_server": KICK_SERVER, "stream_key": "", "advanced": True,
        "video_encoder": enc_id, "video_encoder_settings": s, "audio_encoder": "ffmpeg_aac",
        "audio_encoder_settings": {"bitrate": 160}, "audio_track": 0, "scale": False,
        "frame_rate_divisor": 1, "scale_type": 3}]}


# ------------------------------------------------------------------------------------------ main
def main():
    ap = argparse.ArgumentParser(description="Advance OBS installer")
    ap.add_argument("--setups")
    ap.add_argument("--rec-dir")
    ap.add_argument("--clean-dir")
    ap.add_argument("--capture")
    ap.add_argument("--webcam")
    ap.add_argument("--mic")
    ap.add_argument("--brand")
    ap.add_argument("--youtube")
    ap.add_argument("--kick-channel")
    ap.add_argument("--default")
    ap.add_argument("--no-shortcuts", action="store_true")
    ap.add_argument("--yes", action="store_true")
    ap.add_argument("--obs-config")
    a = ap.parse_args()
    auto = a.yes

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
    try:
        import tkinter  # noqa: F401
        ok("Python %s (with tkinter for the popups)" % sys.version.split()[0])
    except ImportError:
        warn("Python has no tkinter. Reinstall Python from python.org with 'tcl/tk and IDLE' ticked.")
        problems += 1
    pythonw = find_pythonw()
    if not pythonw:
        warn("pythonw.exe not found next to %s" % sys.executable)
        problems += 1

    obs_exe, obs_ver = find_obs()
    if not obs_exe:
        warn("OBS Studio is not installed. Get it from https://obsproject.com (30 or newer), open it once, "
             "close it, then run this again.")
        return 1
    major = int(re.match(r"(\d+)", obs_ver or "0").group(1)) if re.match(r"(\d+)", obs_ver or "") else 0
    if major and major < 30:
        warn("OBS %s is too old, 30 or newer is needed (https://obsproject.com)." % obs_ver)
        return 1
    ok("OBS Studio %s  (%s)" % (obs_ver or "?", obs_exe))

    cfg = a.obs_config or os.path.join(os.environ["APPDATA"], "obs-studio")
    if not a.obs_config:
        if not os.path.isdir(os.path.join(cfg, "basic")):
            warn("OBS has never been opened on this PC. Open OBS once (skip the wizard), close it, run this again.")
            return 1
        while obs_running():
            warn("OBS is open. Close OBS completely (also from the tray), then press Enter.")
            if auto:
                return 1
            input()
    os.makedirs(os.path.join(cfg, "basic", "profiles"), exist_ok=True)
    os.makedirs(os.path.join(cfg, "basic", "scenes"), exist_ok=True)

    for name, need in (("source-record", "clean gameplay recording"), ("aitum-multistream", "Kick next to YouTube")):
        if plugin_installed(name, obs_exe):
            ok("plugin %s" % name)
        elif install_plugin_zip(name, obs_exe):
            ok("plugin %s installed from the Prerequisites folder" % name)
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
    if problems:
        say("\n  Fix the [!!] lines above for everything to work. You can install now and fix them later.")

    # ---- choices
    say("\n2) Your choices (press Enter to keep the value in [brackets])\n")
    for i, k in enumerate(ORDER, 1):
        say("   %d = %-9s %s" % (i, SETUPS[k]["title"], SETUPS[k]["what"]))
    say("   One main PC for PS5 + PC games = 2,3     The stream laptop of a 2-PC setup = 1")
    old = {}   # answers from the last install (settings.json) are the defaults
    if os.path.isfile(SETTINGS):
        try:
            old = json.load(open(SETTINGS, encoding="utf-8-sig"))
        except ValueError:
            old = {}
    pick = a.setups or ask("   Which setups on THIS PC?", old.get("setups") or "2,3", auto)
    chosen = []
    for p in re.split(r"[,\s]+", pick.strip().lower()):
        k = {"1": "god", "2": "ps5", "3": "pc"}.get(p, p)
        if k in SETUPS and k not in chosen:
            chosen.append(k)
    if not chosen:
        warn("no setup chosen")
        return 1
    chosen.sort(key=ORDER.index)

    drive = "D:\\" if os.path.isdir("D:\\") else os.path.join(os.path.expanduser("~"), "Videos") + "\\"

    def remembered(key, fallback):   # a folder from settings.json, if its drive exists on this PC
        v = old.get(key) or ""
        return v if v and os.path.isdir(os.path.splitdrive(v)[0] + "\\") else fallback
    rec_dir = os.path.abspath(a.rec_dir or ask("   Folder for OBS recordings (camera + mic)",
                                               remembered("rec_dir", drive + "Recordings"), auto))
    clean_dir = os.path.abspath(a.clean_dir or ask("   Folder for clean gameplay (no cam/mic)",
                                                   remembered("clean_dir", drive + "Clean_Gameplay"), auto))
    for d in (rec_dir, clean_dir):
        try:
            os.makedirs(d, exist_ok=True)
        except OSError as e:
            warn("could not create %s: %s" % (d, e))

    brand = a.brand or ask("   Your channel name (shown on the popups)", old.get("brand") or "ADVANCE OBS", auto)
    youtube = a.youtube if a.youtube is not None else ask(
        "   Your YouTube channel (@handle or UC... id, Enter = skip)", old.get("youtube_channel") or "-", auto)
    youtube = "" if youtube.strip() in ("-", "") else youtube.strip()
    kick_ch = a.kick_channel if a.kick_channel is not None else ask(
        "   Your Kick channel name, for the Live Chat dock (Enter = skip)", old.get("kick_channel") or "-", auto)
    kick_ch = "" if kick_ch.strip() in ("-", "") else kick_ch.strip()

    # ---- devices
    ids = video_devices()
    vids = list(ids)
    capture = a.capture or next((v for v in vids if CAPTURE_RE.search(v)), "")
    others = [v for v in vids if v != capture]
    webcam = a.webcam or next((v for v in others if not re.search(r"integrated|\bir\b", v, re.I)),
                              others[0] if others else "")
    for label, name in (("capture card", a.capture), ("webcam", a.webcam)):
        if name and name not in ids:
            warn("%s '%s' is not plugged in right now - pick it later in OBS" % (label, name))
    auds = capture_audio_inputs()
    cap_audio = next((x for x in auds if CAPTURE_AUDIO_RE.search(x) and not x.lower().startswith("microphone")), "")
    needs_card = any(SETUPS[k]["game"] == "capture" for k in chosen)
    if needs_card:
        if capture:
            ok("capture card: %s   (sound: %s)" % (capture, cap_audio or "not found - pick it in OBS"))
        else:
            warn("no capture card found (is it plugged in?). Pick it later in OBS: double-click 'Capture Card'.")
    if webcam:
        ok("webcam: %s" % webcam)
    else:
        warn("no webcam found - the webcam is hidden in the Game scene")
    mic_want = a.mic or old.get("mic") or "webcam"
    mic_name, mic_id = pick_mic(mic_want, webcam, mic_inputs())
    if mic_name:
        ok("mic: %s  (Game scene only; no mic on Intro / Outro / Break)" % mic_name)
    else:
        warn("mic '%s' not found - using the Windows default mic. Change it in OBS: double-click 'Mic'."
             % mic_want)
    devices = {"capture": capture, "capture_audio": cap_audio, "webcam": webcam, "ids": ids, "mic_id": mic_id}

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
    upath = os.path.join(cfg, "user.ini")
    user_layout = ini_get(read_text(upath)[0], "BasicWindow", "DockState") if os.path.isfile(upath) else ""

    for k in chosen:
        st = SETUPS[k]
        pdir = os.path.join(cfg, "basic", "profiles", st["dir"])
        save_old(pdir)
        ini, s_set, r_set, svc = build_profile(st, rec_dir, stream_kind)
        os.makedirs(pdir, exist_ok=True)
        if not os.path.isfile(os.path.join(pdir, "service.json")):   # keep a connected YouTube account
            write_json(os.path.join(pdir, "service.json"), svc)
            write_text(os.path.join(pdir, "basic.ini"), ini, bom=True)
        else:
            # re-install: keep the [YouTube]/[Auth] login lines of the existing profile
            cur, bom = read_text(os.path.join(pdir, "basic.ini")) if os.path.isfile(
                os.path.join(pdir, "basic.ini")) else ("", True)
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
            svc = next((l.split("=", 1)[1].strip() for l in keep.get("Auth", []) if l.startswith("Type=")), "")
            if svc.startswith("YouTube"):
                layout = ini_get(cur, svc, "DockState") or user_layout
                if layout:
                    ini = ini_set(ini, svc, "DockState", hide_docks(layout, HIDE_DOCKS)[0])
            write_text(os.path.join(pdir, "basic.ini"), ini, bom=True)
        write_json(os.path.join(pdir, "streamEncoder.json"), s_set)
        write_json(os.path.join(pdir, "recordEncoder.json"), r_set)
        col = build_collection(st, st, {"intro": intro, "outro": outro, "clean": clean_dir}, devices, clean_kind)
        cpath = os.path.join(cfg, "basic", "scenes", st["dir"] + ".json")
        save_old(cpath)
        write_json(cpath, col)
        ok("setup '%s': profile + scene collection" % st["title"])

    # WebSocket (the popups, the Stop-with-Outro helper and the Live Chat server talk to OBS through it)
    wpath = os.path.join(cfg, "plugin_config", "obs-websocket", "config.json")
    save_old(wpath)
    ws = {}
    if os.path.isfile(wpath):
        try:
            ws = json.load(open(wpath, encoding="utf-8-sig"))
        except ValueError:
            ws = {}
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
    if os.path.isfile(old_end_dock):
        os.remove(old_end_dock)

    # Aitum Multistream: a Kick slot for each new profile (you paste the key in the dock)
    apath = os.path.join(cfg, "plugin_config", "aitum-multistream", "config.json")
    save_old(apath)
    ac = {}
    if os.path.isfile(apath):
        try:
            ac = json.load(open(apath, encoding="utf-8-sig"))
        except ValueError:
            ac = {}
    have = {p.get("name") for p in ac.get("profiles", [])}
    for k in chosen:
        if SETUPS[k]["title"] not in have:
            ac.setdefault("profiles", []).append(aitum_profile(SETUPS[k]["title"], stream_kind))
    write_json(apath, ac)
    ok("Aitum Multistream: Kick slot ready for each setup (paste your Kick key in its dock)")

    # user.ini (OBS 31+) or global.ini: the dock + which setup OBS opens with
    gpath = os.path.join(cfg, "user.ini")
    if not os.path.isfile(gpath) and os.path.isfile(os.path.join(cfg, "global.ini")):
        gpath = os.path.join(cfg, "global.ini")
    save_old(gpath)
    gtxt, gbom = read_text(gpath) if os.path.isfile(gpath) else ("", True)
    try:
        docks = json.loads(ini_get(gtxt, "BasicWindow", "ExtraBrowserDocks") or "[]")
    except ValueError:
        docks = []
    old_chat = next((x for x in docks if x.get("title") == "Live Chat"), None)
    docks = [x for x in docks if x.get("title") not in ("End Stream", "Live Chat")]   # End Stream: old dock
    # Live Chat: YouTube chat (top) + Kick chat (bottom). The dock opens a local file that waits for
    # Live-Chat\chat_server.py (started by intro_outro_controls.lua) and then loads http://localhost:53691
    chat_url = "file:///" + urllib.parse.quote(os.path.join(HERE, "Live-Chat", "live_chat_dock.html")
                                               .replace("\\", "/"), safe="/:")
    docks.append({"title": "Live Chat", "url": chat_url,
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
    first = first if first in chosen else chosen[0]
    st = SETUPS[first]
    for key, val in (("Profile", st["title"]), ("ProfileDir", st["dir"]),
                     ("SceneCollection", st["title"]), ("SceneCollectionFile", st["dir"] + ".json")):
        gtxt = ini_set(gtxt, "Basic", key, val)
    write_text(gpath, gtxt, bom=gbom)
    ok("Live Chat dock added (YouTube%s); OBS opens with '%s'"
       % (" + Kick '%s'" % kick_ch if kick_ch else ", Kick needs --kick-channel", st["title"]))

    # settings.json for the scripts
    write_text(SETTINGS, json.dumps({"brand": brand, "youtube_channel": youtube, "python": pythonw,
                                     "setups": ",".join(str(ORDER.index(k) + 1) for k in chosen),
                                     "rec_dir": rec_dir, "clean_dir": clean_dir, "mic": mic_want,
                                     "kick_channel": kick_ch}, indent=2) + "\n")
    ok("settings.json (channel name, YouTube channel, Python)")

    # desktop shortcuts: one icon per setup
    if not a.no_shortcuts and not a.obs_config:
        for k in chosen:
            st = SETUPS[k]
            r = ps("$d=[Environment]::GetFolderPath('Desktop'); $l=Join-Path $d ('OBS - ' + $env:AO_T + '.lnk');"
                   "$s=(New-Object -ComObject WScript.Shell).CreateShortcut($l); $s.TargetPath=$env:AO_EXE;"
                   "$s.Arguments=('--profile \"' + $env:AO_T + '\" --collection \"' + $env:AO_T + '\"');"
                   "$s.WorkingDirectory=(Split-Path $env:AO_EXE); $s.IconLocation=$env:AO_EXE + ',0'; $s.Save(); $l",
                   {"AO_T": st["title"], "AO_EXE": obs_exe})
            ok("desktop icon: %s" % (r[-1] if r else "OBS - " + st["title"]))

    if os.path.isdir(backup):
        ok("old files backed up to %s" % backup)

    say("\n4) Last steps (once)\n")
    say("   a) Open OBS with a desktop icon 'OBS - <setup>'.")
    say("   b) Settings > Stream > Connect Account (YouTube).   (once per setup)")
    say("   c) Kick: Docks > Aitum Multistream > Kick (gear) > paste your Kick stream key.")
    if os.path.isfile(os.path.join(HERE, "Kick-Sync", "kick_tokens.json")):
        say("   d) Kick title sync: already connected (login files are in Kick-Sync).")
    else:
        say("   d) Kick/Twitch title sync (optional): Kick-Sync\\Setup-Kick-Sync.bat (see README).")
    if needs_card:
        say("   e) PS5: Settings > System > HDMI: HDCP OFF, Video Output 1080p, HDR off, RGB Range Full.")
        say("      No picture? Double-click 'Capture Card' in OBS and pick your card + its audio.")
    say("\nDone. Start Streaming = Intro > game > YouTube + Kick live + 'Stream + pure gameplay, or only stream?'.")
    say("Live Chat dock (Docks > Live Chat) = YouTube chat on top, Kick chat below.")
    say("Stop Streaming / Stop Recording (or Ctrl+Alt+O) = Outro, then everything stops by itself.")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        say("\nStopped.")
        sys.exit(1)
