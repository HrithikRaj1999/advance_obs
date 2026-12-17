"""ADVANCE OBS - copy the REAL YouTube broadcast (title, #tags) to Kick + Twitch, at the same time.

Why: OBS only remembers the title typed in Manage Broadcast the last time "remember" was used, so
Kick/Twitch kept getting an old title ("Day 7") while the actual YouTube broadcast said "Day 9".
This script asks YouTube itself what is live (or about to go live) on the channel and uses that.

Called by intro_outro_controls.lua on Start Streaming (hidden, OBS never waits):
    pythonw -I stream_sync.py sync <fallback-title-file> <category> Kick Twitch
As soon as YouTube shows the broadcast (the one Manage Broadcast created: "upcoming" at Start
Streaming, usually found within 1-2 s), it sends to each platform, so they go live with the same title:
    title     -> Kick + Twitch
    category  -> Kick + Twitch (the "Game / category" box in the OBS script panel; YouTube itself
                 only says "Gaming", it has no game to copy)
    tags      -> Kick + Twitch, from #hashtags in the YouTube title/description (left as-is if none)
Then it keeps watching (every 10 s until YouTube shows it live, then every 60 s while it is live) and
sends again only when the YouTube title or #tags change, so a title edited mid-stream follows too.
It stops when the broadcast ends. If YouTube never shows a broadcast (WAIT_SECONDS), the OBS Manage
Broadcast title is used, as before.

The YouTube description + thumbnail are saved next to this script (latest_broadcast.json,
latest_thumbnail.jpg). Kick's and Twitch's APIs have NO field for a stream description or a custom
stream thumbnail (checked 2026-12-11: Kick's PATCH /public/v1/channels takes only stream_title,
category_id and custom_tags; Kick/Twitch take the thumbnail from the live video), so those can't be pushed.

Manual test (does not wait, uses whatever is live/last on YouTube):
    python stream_sync.py check
    python stream_sync.py sync-now Kick Twitch
Only the Python standard library is used.
"""
import importlib.util, json, os, re, sys, time, urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
LOG_FILE = os.path.join(HERE, "stream_sync.log")
INFO_FILE = os.path.join(HERE, "latest_broadcast.json")
THUMB_FILE = os.path.join(HERE, "latest_thumbnail.jpg")



def load_settings():
    """settings.json in the package folder (written by the installer)."""
    try:
        with open(os.path.join(ROOT, "settings.json"), encoding="utf-8-sig") as f:
            st = json.load(f)
    except (OSError, ValueError):
        return {}
    if st.get("youtube") is False:      # YouTube switched off in the installer: no title to read
        st["youtube_channel"] = ""
    return st


def channel_url(ch):
    """'UC...' channel id, '@handle' or a youtube.com link -> (live page URL, channel id or '')."""
    ch = (ch or "").strip().rstrip("/")
    m = re.search(r"(UC[\w-]{22})", ch)
    if m:
        return f"https://www.youtube.com/channel/{m.group(1)}/live", m.group(1)
    m = re.search(r"(@[\w.\-]+)", ch)
    if m:
        return f"https://www.youtube.com/{m.group(1)}/live", ""
    return None, ""


# your channel: settings.json -> "youtube_channel" ("@handle" or the "UC..." id)
LIVE_URL, YT_CHANNEL_ID = channel_url(load_settings().get("youtube_channel"))
WAIT_SECONDS = 360   # YouTube needs ~10-60 s after Start Streaming to flip the broadcast to live
POLL_SECONDS = 10    # until YouTube shows the broadcast live
FOLLOW_SECONDS = 60  # while it is live: re-send only if the title / #tags change
FOLLOW_HOURS = 14    # stop following after this, whatever happens
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36"

PLATFORMS = {
    "Kick": os.path.join(ROOT, "Kick-Sync", "kick_sync.py"),
    "Twitch": os.path.join(ROOT, "Twitch-Sync", "twitch_sync.py"),
}


def log(msg):
    line = time.strftime("%Y-%m-%d %H:%M:%S ") + msg
    try:
        with open(LOG_FILE, "a", encoding="utf-8") as f:
            f.write(line + "\n")
        if os.path.getsize(LOG_FILE) > 200_000:
            lines = open(LOG_FILE, encoding="utf-8").read().splitlines()[-500:]
            open(LOG_FILE, "w", encoding="utf-8").write("\n".join(lines) + "\n")
    except OSError:
        pass
    try:
        print(line)
    except Exception:  # pythonw has no console / cp1252 console and emoji
        pass


def fetch(url, timeout=20):
    req = urllib.request.Request(url, headers={
        "User-Agent": UA, "Accept-Language": "en-US,en;q=0.9", "Cookie": "CONSENT=YES+1; SOCS=CAI"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


def youtube_live():
    """The broadcast on the channel's /live page: dict(video_id, title, description, thumbnail, live, upcoming) or None."""
    if not LIVE_URL:
        return None  # no channel in settings.json: the OBS Manage Broadcast title is used
    try:
        html = fetch(LIVE_URL).decode("utf-8", "replace")
    except Exception as e:
        log(f"YouTube page not reachable: {type(e).__name__}: {e}")
        return None
    m = re.search(r"ytInitialPlayerResponse\s*=\s*(\{.+?\});\s*(?:var |</script)", html)
    if not m:
        return None  # no live/upcoming video: /live shows the channel page
    try:
        v = json.loads(m.group(1)).get("videoDetails") or {}
    except ValueError:
        return None
    if YT_CHANNEL_ID and v.get("channelId") and v["channelId"] != YT_CHANNEL_ID:
        return None
    thumbs = (v.get("thumbnail") or {}).get("thumbnails") or []
    return {
        "video_id": v.get("videoId", ""),
        "title": v.get("title", ""),
        "description": v.get("shortDescription", ""),
        "thumbnail": thumbs[-1]["url"] if thumbs else "",
        "live": bool(v.get("isLive")),
        "upcoming": bool(v.get("isUpcoming")),
    }


def tags_from(*texts):
    """#hashtags -> tags valid on both Twitch and Kick (letters/digits only, no spaces or _, <= 25 chars, max 10)."""
    out, seen = [], set()
    for t in texts:
        for h in re.findall(r"#(\w+)", t or ""):
            h = re.sub(r"[\W_]", "", h)[:25]
            if len(h) < 2 or h.isdigit():
                continue   # "#0" from "0-13" made Kick refuse the whole update (2026-12-09)
            if h.lower() not in seen:
                seen.add(h.lower())
                out.append(h)
    return out[:10]


def save_broadcast(b):
    try:
        with open(INFO_FILE, "w", encoding="utf-8") as f:
            json.dump(dict(b, saved=time.strftime("%Y-%m-%d %H:%M:%S")), f, indent=2, ensure_ascii=False)
        if b.get("thumbnail"):
            data = fetch(b["thumbnail"])
            with open(THUMB_FILE, "wb") as f:
                f.write(data)
    except Exception as e:
        log(f"could not save thumbnail/description: {type(e).__name__}: {e}")


def load_platform(name):
    spec = importlib.util.spec_from_file_location(name.lower() + "_sync", PLATFORMS[name])
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def push(platforms, title, category, tags):
    off = {n for n in PLATFORMS if load_settings().get(n.lower()) is False}   # switched off in the installer
    for name in platforms:
        if name not in PLATFORMS or name in off:
            continue
        try:
            mod = load_platform(name)
            ok = mod.set_info(title, category, tags or None)
            log(f"{name}: {'updated' if ok else 'FAILED - see ' + os.path.basename(PLATFORMS[name]).replace('.py', '.log')}")
        except SystemExit as e:
            log(f"{name}: ERROR {e.code}")
        except Exception as e:
            log(f"{name}: ERROR {type(e).__name__}: {e}")


def send_broadcast(b, category, platforms, sent):
    """Push b's title + #tags unless exactly that was sent already. Returns what was sent."""
    title, tags = b["title"], tags_from(b["title"], b["description"])
    if (b["video_id"], title, tags) == sent:
        return sent
    state = "live" if b["live"] else "upcoming"
    if sent and sent[0] == b["video_id"]:
        log(f"YouTube title/#tags changed ({state}) {b['video_id']}: '{title}'")
    else:
        log(f"YouTube broadcast ({state}) {b['video_id']}: '{title}'")
    save_broadcast(b)
    push(platforms, title, category, tags)
    return b["video_id"], title, tags


def sync(fallback_title, category, platforms, wait=True, follow=True):
    sent = None   # (video_id, title, tags) last sent
    b = None
    deadline = time.time() + (WAIT_SECONDS if wait and LIVE_URL else 0)
    while True:
        b = youtube_live()
        if b and (b["live"] or b["upcoming"]) and b["title"]:
            # send at once (upcoming = the broadcast Manage Broadcast just created), so Kick/Twitch go
            # live with the same title as YouTube; sent again only if YouTube's live title differs
            sent = send_broadcast(b, category, platforms, sent)
            if b["live"]:
                break
        if time.time() >= deadline:
            break
        time.sleep(POLL_SECONDS)
    if sent is None:
        title, tags = fallback_title, tags_from(fallback_title)
        log("no YouTube broadcast found" + (f" after {WAIT_SECONDS}s" if wait else "") +
            f" - using the OBS Manage Broadcast title '{title}'")
        if not (title or "").strip():
            log("no title at all - Kick/Twitch left as they are")
            return
        push(platforms, title, category, tags)
        return
    if follow and b and b["live"]:
        follow_live(sent, category, platforms)


def follow_live(sent, category, platforms):
    """While the same broadcast stays live: send again when its title or #tags change on YouTube."""
    misses, end = 0, time.time() + FOLLOW_HOURS * 3600
    while time.time() < end:
        time.sleep(FOLLOW_SECONDS)
        b = youtube_live()
        if not b or b["video_id"] != sent[0] or not b["live"]:
            misses += 1          # ended (or a new stream: that one has its own copy of this script)
            if misses >= 3:
                log(f"YouTube broadcast {sent[0]} ended - title sync done")
                return
            continue
        misses = 0
        if b["title"]:
            sent = send_broadcast(b, category, platforms, sent)


def main(argv):
    try:
        if len(argv) >= 2 and argv[1] == "check":
            b = youtube_live()
            print(json.dumps(b, indent=2, ensure_ascii=True) if b else "Nothing live/upcoming on YouTube right now.")
            if b:
                print("tags:", tags_from(b["title"], b["description"]))
        elif len(argv) >= 2 and argv[1] == "sync-now":
            sync("", "Grand Theft Auto VI", argv[2:] or list(PLATFORMS), wait=False, follow=False)
        elif len(argv) >= 4 and argv[1] == "sync":
            fb = open(argv[2], encoding="utf-8").read() if os.path.exists(argv[2]) else ""
            sync(fb, argv[3], argv[4:] or list(PLATFORMS))
        else:
            print(__doc__)
            return 2
    except Exception as e:
        log(f"ERROR: {type(e).__name__}: {e}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
