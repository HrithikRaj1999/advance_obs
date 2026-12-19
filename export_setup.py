"""Copy THIS PC's tuned OBS setup into the installer templates, so a new PC gets exactly the same.

    py -3 -I export_setup.py            (OBS may be open; it reads the saved files)

You don't have to run it: Live-Chat\\chat_server.py (started by OBS) runs it by itself every time OBS
closes, so the templates always match your last OBS session. settings.json "auto_export": false = off.

Reads %APPDATA%\\obs-studio\\basic\\scenes\\AO_PS5.json + AO_PC_Game.json (every source, filter, volume,
position, the square cam, Live Subs, socials, game audio, mic chain, script settings) and writes
obs-templates\\collection_ps5.json + collection_pc.json. install.py / installer.ps1 build from these.

What is NOT copied (each PC fills its own):
  - device ids (webcam, capture card, mic, card audio, monitor)  -> {{WEBCAM_ID}} {{CAPTURE_ID}} {{MIC_ID}} ...
  - folders (this folder, clean gameplay folder, intro/outro)    -> {{ROOT}} {{CLEAN_DIR}} {{INTRO_VIDEO}} ...
  - overlay page links with your names                            -> {{LIVE_SUBS_URL}} {{SOCIALS_URL}} {{RING_URL}}
  - stream keys, YouTube / Kick logins, the WebSocket password: they are not in these files at all
    (they live in the profile / plugin configs, which this script does not read).
The device NAMES (e.g. "Logi C270 HD WebCam") are kept as hints, so the installer picks the same devices
on the new PC and keeps their exact modes (1080p60 YUY2 card, 720p30 MJPEG webcam).
"""
import json, os, re, sys

HERE = os.path.dirname(os.path.abspath(__file__))
CFG = os.path.join(os.environ.get("APPDATA", ""), "obs-studio")
OUT = os.path.join(HERE, "obs-templates")
SETUPS = {"AO_PS5.json": "collection_ps5.json", "AO_PC_Game.json": "collection_pc.json"}
KSCAT = "{65e8773d-8f56-11d0-a3b9-00a0c9223196}"


def settings():
    try:
        return json.load(open(os.path.join(HERE, "settings.json"), encoding="utf-8-sig"))
    except (OSError, ValueError):
        return {}


def ps_lines(cmd):
    import subprocess
    try:
        r = subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", cmd],
                           capture_output=True, text=True, timeout=60)
        return [l.strip() for l in r.stdout.splitlines() if l.strip()]
    except Exception:
        return []


def audio_names():
    """{wasapi device id: friendly name} of every audio endpoint Windows knows (plugged in or not)."""
    out = {}
    for line in ps_lines("Get-PnpDevice -Class AudioEndpoint -ErrorAction SilentlyContinue | "
                         "ForEach-Object { $_.FriendlyName + '|' + $_.InstanceId }"):
        name, _, inst = line.partition("|")
        if name and inst:
            out[inst.rsplit("\\", 1)[-1].lower()] = name
    return out


def plain(name):
    """'Microphone (5- Audio Array AM-C1 Device)' -> 'Microphone (Audio Array AM-C1 Device)' (the number changes)."""
    return re.sub(r"\(\d+- ", "(", name or "")


def dshow_name(device_id):
    """'Logi C270 HD WebCam:\\\\?\\usb#22...' -> 'Logi C270 HD WebCam' (OBS encodes : as #3A)."""
    return (device_id or "").split(":", 1)[0].replace("#3A", ":").replace("#22", "#")


def normalize_items(scene_settings):
    """Absolute positions back to the 1920x1080 reference (OBS 33 keeps *_rel values; the installer
    scales them to each PC's canvas)."""
    for i in scene_settings.get("items", []):
        if "pos_rel" in i:
            i["pos"] = {"x": round(i["pos_rel"]["x"] * 540 + 960, 2) + 0.0, "y": round(i["pos_rel"]["y"] * 540 + 540, 2) + 0.0}
        if "bounds_rel" in i:
            i["bounds"] = {"x": round(i["bounds_rel"]["x"] * 540, 2) + 0.0, "y": round(i["bounds_rel"]["y"] * 540, 2) + 0.0}
        if "scale_rel" in i:
            ref = (i.get("scale_ref") or {}).get("y") or 1080.0
            i["scale"] = {"x": i["scale_rel"]["x"] * ref / 1080.0, "y": i["scale_rel"]["y"] * ref / 1080.0}


def export(src_name, dst_name, names, problems):
    d = json.load(open(os.path.join(CFG, "basic", "scenes", src_name), encoding="utf-8-sig"))
    st = settings()
    root = HERE.replace("\\", "/")
    clean = (st.get("clean_dir") or "").replace("\\", "/")
    hints = {}
    d["name"] = "{{NAME}}"
    d["resolution"] = {"x": 1920, "y": 1080}
    for s in d["sources"]:
        cfg, sid, nm = s.get("settings", {}), s["id"], s["name"]
        for f in s.get("filters", []):        # also on a scene ("Game Feed" carries the clean recorder)
            if f["id"] == "source_record_filter" and "path" in f["settings"]:
                f["settings"]["path"] = "{{CLEAN_DIR}}"
        if sid == "scene":
            normalize_items(cfg)
            continue
        if sid == "dshow_input":
            role = "capture" if nm == "Capture Card" else "webcam"
            hints[role] = dshow_name(cfg.get("video_device_id"))
            for k in ("video_device_id", "last_video_device_id"):
                if k in cfg:
                    cfg[k] = "{{CAPTURE_ID}}" if role == "capture" else "{{WEBCAM_ID}}"
            if cfg.get("audio_device_id"):
                hints["capture_dshow_audio"] = dshow_name(cfg["audio_device_id"])
                cfg["audio_device_id"] = "{{CAPTURE_DSHOW_AUDIO_ID}}"
        elif sid == "wasapi_input_capture":
            dev = (cfg.get("device_id") or "").lower()
            role = "mic" if nm == "Mic" else "capture_audio"
            if dev and dev != "default":
                hints[role] = plain(names.get(dev, ""))
                cfg["device_id"] = "{{MIC_ID}}" if role == "mic" else "{{CAPTURE_AUDIO_ID}}"
        elif sid == "monitor_capture":
            cfg["monitor_id"] = "{{MONITOR_ID}}"
        elif sid == "ffmpeg_source" and nm in ("Intro Video", "Outro Video"):
            cfg["local_file"] = "{{INTRO_VIDEO}}" if nm == "Intro Video" else "{{OUTRO_VIDEO}}"
        elif sid == "browser_source":
            url = cfg.get("url", "")
            for page, ph in (("live_subs.html", "{{LIVE_SUBS_URL}}"), ("socials.html", "{{SOCIALS_URL}}"),
                             ("cam_frame.html", "{{RING_URL}}")):
                if page in url:
                    cfg["url"] = ph
    txt = json.dumps(d, indent=4, ensure_ascii=False)
    # every other path to this folder (mask image, break screens, scripts, socials.png, border)
    txt = txt.replace(json.dumps(root)[1:-1], "{{ROOT}}")
    if clean:
        txt = txt.replace(json.dumps(clean)[1:-1], "{{CLEAN_DIR}}")
    for bad in re.findall(r'"[A-Za-z]:[\\/][^"]*"|\\\\\\\\\?\\\\[^"]*|\{0\.0\.\d\.[^"]*', txt):
        problems.append("%s: still holds a PC-specific value: %s" % (dst_name, bad[:90]))
    out = json.loads(txt)
    out["advance_obs"] = {"exported_from": src_name, "device_hints": hints,
                          "note": "made by export_setup.py from a working PC; install.py fills the {{...}} values"}
    txt = json.dumps(out, indent=4, ensure_ascii=False) + "\n"
    path = os.path.join(OUT, dst_name)
    try:
        same = open(path, encoding="utf-8").read() == txt
    except OSError:
        same = False
    if not same:              # unchanged setup = file untouched (no git change)
        with open(path, "w", encoding="utf-8", newline="\n") as f:
            f.write(txt)
    hints["_changed"] = not same
    return hints


def main():
    if not os.path.isdir(os.path.join(CFG, "basic", "scenes")):
        print("No OBS setup found in %s" % CFG)
        return 1
    names = audio_names()
    problems, done = [], 0
    for src, dst in SETUPS.items():
        if not os.path.isfile(os.path.join(CFG, "basic", "scenes", src)):
            print("  [--]  %s not found, skipped" % src)
            continue
        hints = export(src, dst, names, problems)
        changed = hints.pop("_changed", True)
        done += 1
        print("  [OK]  %s -> obs-templates\\%s (%s)   devices: %s" % (src, dst, "updated" if changed else "no change",
                                                                    ", ".join("%s=%s" % (k, v) for k, v in hints.items() if v) or "-"))
    for p in problems:
        print("  [!!]  " + p)
    return 0 if done and not problems else 1


if __name__ == "__main__":
    sys.exit(main())
