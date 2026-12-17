"""ADVANCE OBS - "Live Chat" dock (YouTube live chat + Kick chat + live viewer counts) and the
"Live Subs" counts shown on the stream above the webcam (Live-Chat\\live_subs.html, a Browser source).

Why a tiny local web server: YouTube only shows its live chat inside another page when that page comes
from a real web address and says so (embed_domain=localhost). A local file is refused (blank chat).
So this server (http://localhost:53691, reachable from THIS PC only) serves the dock page.
The OBS dock opens Live-Chat\\live_chat_dock.html (a local file); it waits for this server, then loads it.

Started hidden by intro_outro_controls.lua when OBS loads its scripts. It quits by itself when OBS
closes. Only one copy runs: if the port is taken it is already running and this copy just exits.

YouTube chat: follows your live broadcast by itself. While OBS is streaming it asks YouTube what is
live/upcoming on your channel (the same check as Stream-Sync\\stream_sync.py, settings.json
"youtube_channel") every 15 s until found, then every 5 min. When OBS is not streaming, YouTube is
asked only once (when the server starts).
Kick chat: kick.com's own popout chat for settings.json "kick_channel" (your Kick channel name).

Viewers (the eye in each chat's header), every 10 s while OBS is streaming:
  YouTube = YouTube's own exact "watching now" number of your live broadcast
  Kick    = Kick's viewer count (Kick's API when Kick-Sync\\kick_app.json is set up, else kick.com's page)
"Live Subs" (on the stream, Game scene): YouTube subscribers (public number: exact under 1,000, rounded
by YouTube above), Kick followers, Kick paid subs (needs Kick-Sync\\kick_app.json). Every 10-60 s while
streaming, every 10 min otherwise. Kick's API is used with the app's own id/secret only (an app token
kept in memory); your Kick login (kick_tokens.json) is not touched.

    python chat_server.py                    run it (normally OBS does this)
    python chat_server.py --port 53692       a 2nd copy for testing (OBS's copy keeps running)
    python chat_server.py check [VIDEO_ID]   print what the dock would show right now, then exit
Test page: http://localhost:53691/?v=VIDEO_ID&kick=CHANNEL  (any live YouTube video / Kick channel)
           http://localhost:53691/live_subs.html?kick=CHANNEL  (the on-stream counts; ?demo=1 = fake numbers)
Only the Python standard library is used.
"""
import http.server, importlib.util, json, os, re, subprocess, sys, threading, time, urllib.parse, urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
PORT = 53691
PAGE = os.path.join(HERE, "live_chat.html")
OVERLAY = os.path.join(HERE, "live_subs.html")
LOG_FILE = os.path.join(HERE, "chat_server.log")
VIEWERS_EVERY = 10       # s, while streaming: YouTube + Kick "watching now" (and Kick followers / subs)
SUBS_EVERY = 60          # s, while streaming: YouTube subscribers
IDLE_EVERY = 600         # s, when not streaming: subs / followers
STARTED = time.strftime("%Y%m%d%H%M%S")
SETTINGS_FILE = os.path.join(ROOT, "settings.json")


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
        print(line, flush=True)
    except Exception:  # pythonw: no console
        pass


NOTES = {}


def note(key, msg):
    """Log a problem once (not every 10 s); msg "" = that part works again."""
    if msg and NOTES.get(key) != msg:
        log(msg)
    NOTES[key] = msg


def short(e):
    return "%s: %s" % (type(e).__name__, str(e)[:150])


def load_settings():
    try:
        with open(os.path.join(ROOT, "settings.json"), encoding="utf-8-sig") as f:
            st = json.load(f)
    except (OSError, ValueError):
        return {}
    # a platform switched off in the installer ("youtube": false / "kick": false) counts as no channel:
    # no chat, no viewers, no subscriber count for it
    for on, ch in (("youtube", "youtube_channel"), ("kick", "kick_channel")):
        if st.get(on) is False:
            st[ch] = ""
    return st


def load_module(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def kick_channel():
    """settings.json "kick_channel": a name, or a kick.com link -> the channel name (slug)."""
    k = (load_settings().get("kick_channel") or "").strip().rstrip("/")
    m = re.search(r"kick\.com/(?:popout/)?([\w-]+)", k)
    return (m.group(1) if m else k).lower()


stream_sync = load_module("stream_sync", os.path.join(ROOT, "Stream-Sync", "stream_sync.py"))   # youtube_live()
acr = load_module("ask_clean_record", os.path.join(ROOT, "Intro-Outro", "ask_clean_record.py"))  # OBS client
try:
    kick_sync = load_module("kick_sync", os.path.join(ROOT, "Kick-Sync", "kick_sync.py"))         # Kick API helper
except Exception:
    kick_sync = None

STATE = {"video_id": "", "state": "offline", "title": "", "streaming": False}
STATS = {"yt_viewers": None, "kick_viewers": None, "kick_live": False,
         "yt_subs": None, "yt_subs_text": "", "yt_subs_exact": False,
         "kick_followers": None, "kick_subs": None,
         "start": {}}   # the sub / follower counts when this stream started (for "+N this stream")
LOCK = threading.Lock()


# ---------------------------------------------------------------- viewers + subs
YT = {"client": "2.20261209.09.00"}   # YouTube's web client version, refreshed from YouTube's own pages
UNITS = {"": 1, "K": 1_000, "M": 1_000_000, "B": 1_000_000_000}


def get_json(url, body=None, headers=None, timeout=15):
    h = {"User-Agent": stream_sync.UA, "Accept": "application/json", "Accept-Language": "en-US,en;q=0.9"}
    h.update(headers or {})
    with urllib.request.urlopen(urllib.request.Request(url, data=body, headers=h), timeout=timeout) as r:
        return json.loads(r.read())


def find_key(o, key):
    """The first value of `key` anywhere inside YouTube's nested JSON."""
    if isinstance(o, dict):
        if key in o:
            return o[key]
        o = list(o.values())
    if isinstance(o, list):
        for v in o:
            r = find_key(v, key)
            if r is not None:
                return r
    return None


def youtube_viewers(video_id):
    """People watching the live broadcast right now (YouTube's exact number), or None when it isn't live."""
    body = json.dumps({"context": {"client": {"clientName": "WEB", "clientVersion": YT["client"], "hl": "en", "gl": "US"}},
                       "videoId": video_id}).encode()
    try:   # the same call YouTube's own watch page makes to update its "watching now"
        d = get_json("https://www.youtube.com/youtubei/v1/updated_metadata?prettyPrint=false", body,
                     {"Content-Type": "application/json", "Origin": "https://www.youtube.com"})
        r = find_key(find_key(d, "updateViewershipAction") or {}, "videoViewCountRenderer")
        if isinstance(r, dict):
            n = str(r.get("originalViewCount") or "")
            return int(n) if r.get("isLive") and n.isdigit() else None
    except Exception as e:
        note("ytv", "YouTube viewers: %s - using the watch page" % short(e))
    html = stream_sync.fetch("https://www.youtube.com/watch?v=" + urllib.parse.quote(video_id)).decode("utf-8", "replace")
    m = re.search(r'"videoViewCountRenderer":\{"viewCount":\{"runs":\[\{"text":"([\d,. ]+)"\},\{"text":" watching', html)
    return int(re.sub(r"\D", "", m.group(1))) if m else None


def youtube_subs():
    """(number, text as YouTube shows it, exact?) from your channel page, or None."""
    if not stream_sync.LIVE_URL:
        return None
    html = stream_sync.fetch(stream_sync.LIVE_URL.rsplit("/live", 1)[0]).decode("utf-8", "replace")
    v = re.search(r'"INNERTUBE_CLIENT_VERSION":"([\d.]+)"', html)
    if v:
        YT["client"] = v.group(1)
    # YouTube serves 2 page versions at random (seen 2026-12-14): the header has "content":"35 subscribers",
    # or only "accessibilityLabel":"35 subscribers, 499 videos". Try the header's own forms first.
    for pat in (r'"accessibilityLabel":"([\d.,]+)\s?([KMB]?) subscribers?, [\d.,]+\s?[KMB]? videos?"',
                r'"content":"([\d.,]+)\s?([KMB]?) subscribers?"'):
        m = re.search(pat, html)
        if m:
            break
    if not m:
        return None   # hidden subscriber count, or YouTube changed its page
    n = int(round(float(m.group(1).replace(",", "")) * UNITS[m.group(2)]))
    return n, m.group(1) + m.group(2), not m.group(2)


KICK = {"token": "", "until": 0.0, "retry": 0.0}


def kick_app_token(renew=False):
    """An app token from Kick-Sync\\kick_app.json (the app's own id/secret), kept in memory only."""
    if kick_sync is None:
        return ""
    now = time.time()
    if KICK["token"] and KICK["until"] > now and not renew:
        return KICK["token"]
    if now < KICK["retry"]:
        return ""
    try:
        cid, sec = kick_sync.app_creds()
    except SystemExit:
        KICK["retry"] = now + 3600   # no Kick app set up: kick.com's page is used instead
        return ""
    st, res = kick_sync.api("POST", kick_sync.ID_HOST + "/oauth/token", {
        "grant_type": "client_credentials", "client_id": cid, "client_secret": sec}, form=True)
    if st != 200 or not (res or {}).get("access_token"):
        note("ktok", "Kick app token refused (HTTP %s) - Kick viewers come from kick.com's page" % st)
        KICK.update(token="", retry=now + 600)
        return ""
    note("ktok", "")
    KICK.update(token=res["access_token"], until=now + int(res.get("expires_in") or 3600) - 120)
    return KICK["token"]


def kick_official(slug):
    """Kick's API: the channel (stream.is_live, stream.viewer_count, active_subscribers_count), or None."""
    for renew in (False, True):
        tok = kick_app_token(renew)
        if not tok:
            return None
        st, res = kick_sync.api("GET", kick_sync.API_HOST + "/public/v1/channels?" + urllib.parse.urlencode({"slug": slug}),
                                headers={"Authorization": "Bearer " + tok})
        if st == 401:
            continue
        if st != 200:
            note("kapi", "Kick API: HTTP %s" % st)
            return None
        note("kapi", "")
        return ((res or {}).get("data") or [None])[0]
    return None


def num(v):
    """Kick sends some counts as text ("1726294"): -> int, or None."""
    return int(v) if isinstance(v, int) or (isinstance(v, str) and v.isdigit()) else None


def kick_stats(slug):
    """Kick: dict(live, viewers, followers, subs). A part that can't be read is left out."""
    out = {}
    try:   # kick.com's own channel data (the only place with the follower count)
        p = get_json("https://kick.com/api/v2/channels/" + urllib.parse.quote(slug))
        ls = p.get("livestream") or {}
        out.update(live=bool(ls.get("is_live")), viewers=num(ls.get("viewer_count")))
        if num(p.get("followers_count")) is not None:
            out["followers"] = num(p["followers_count"])
        note("kpage", "")
    except Exception as e:
        note("kpage", "kick.com channel page: " + short(e))
    try:   # Kick's API: viewers + paid subs
        c = kick_official(slug)
        if c:
            s = c.get("stream") or {}
            out.update(live=bool(s.get("is_live")), viewers=num(s.get("viewer_count")))
            if num(c.get("active_subscribers_count")) is not None:
                out["subs"] = num(c["active_subscribers_count"])
    except Exception as e:
        note("kapi", "Kick API: " + short(e))
    if "live" in out and not out["live"]:
        out["viewers"] = None
    elif "live" in out and out["viewers"] is None:
        out["viewers"] = 0
    return out


def put_kick(into, k):
    if "live" in k:
        into.update(kick_live=k["live"], kick_viewers=k["viewers"])
    if "followers" in k:
        into["kick_followers"] = k["followers"]
    if "subs" in k:
        into["kick_subs"] = k["subs"]


def stats_watcher():
    """Keeps STATS fresh: viewers every 10 s while streaming, subs / followers 10 s - 10 min."""
    slug = kick_channel()
    was, last_view, last_subs = False, 0.0, 0.0
    first = True
    while True:
        with LOCK:
            streaming, vid, yt_live = STATE["streaming"], STATE["video_id"], STATE["state"] == "live"
        now, new = time.time(), {}
        if streaming and not was:
            with LOCK:
                STATS["start"] = {}      # count new subs from this Start Streaming
            last_view = last_subs = 0.0
        elif was and not streaming:
            new.update(yt_viewers=None, kick_viewers=None, kick_live=False)
            last_subs = now              # the next idle check in 10 min
        was = streaming
        if streaming and now - last_view >= VIEWERS_EVERY:
            last_view = now
            if vid and yt_live:
                try:
                    new["yt_viewers"] = youtube_viewers(vid)
                    note("ytv", "")
                except Exception as e:
                    note("ytv", "YouTube viewers: " + short(e))
            else:
                new["yt_viewers"] = None
            if slug:
                put_kick(new, kick_stats(slug))
        if now - last_subs >= (SUBS_EVERY if streaming else IDLE_EVERY):
            last_subs = now
            try:
                y = youtube_subs()
                if y:
                    new.update(yt_subs=y[0], yt_subs_text=y[1], yt_subs_exact=y[2])
                note("yts", "" if y else "YouTube subscribers: not shown on the channel page")
            except Exception as e:
                y = None
                note("yts", "YouTube subscribers: " + short(e))
            if not y:                    # no number this time: try again in 1 min, not 10
                last_subs = now - (SUBS_EVERY if streaming else IDLE_EVERY) + 60
            if slug and not streaming:
                put_kick(new, kick_stats(slug))
        with LOCK:
            STATS.update(new)
            if streaming:
                start = STATS["start"]
                for key in ("kick_followers", "kick_subs"):
                    if key not in start and STATS[key] is not None:
                        start[key] = STATS[key]
                if "yt_subs" not in start and STATS["yt_subs"] is not None and STATS["yt_subs_exact"]:
                    start["yt_subs"] = STATS["yt_subs"]
            if first and (new.get("yt_subs") is not None or new.get("kick_followers") is not None):
                first = False
                log("counts: YouTube %s subscribers, Kick %s followers / %s subs (Kick API %s)" % (
                    STATS["yt_subs_text"] or "?", STATS["kick_followers"], STATS["kick_subs"],
                    "on" if KICK["token"] else "off - kick.com page only"))
        time.sleep(1)


TEST = {}
TEST_LOCK = threading.Lock()


def test_stats(vid, slug):
    """?v=VIDEO_ID / ?kick=CHANNEL on the test page: that video's / channel's numbers (asked at most every 10 s)."""
    with TEST_LOCK:
        t, s = TEST.get((vid, slug), (0.0, {}))
        if time.time() - t >= VIEWERS_EVERY:
            s = {"start": {}}
            if vid:
                try:
                    s["yt_viewers"] = youtube_viewers(vid)
                except Exception as e:
                    note("ytv", "YouTube viewers (test): " + short(e))
            if slug:
                s.update(kick=slug, kick_live=False, kick_viewers=None, kick_followers=None, kick_subs=None)
                put_kick(s, kick_stats(slug))
            TEST[(vid, slug)] = (time.time(), s)
        return s


# ---------------------------------------------------------------- the YouTube broadcast
def obs_running():
    try:
        out = subprocess.run(["tasklist", "/FI", "IMAGENAME eq obs64.exe", "/NH"], capture_output=True,
                             text=True, timeout=15, creationflags=0x08000000).stdout
        return "obs64.exe" in out.lower()
    except Exception:
        return True   # can't tell: keep running


class ObsLink:
    """One WebSocket connection kept open (reconnecting would add a line to OBS's log every few seconds)."""

    def __init__(self):
        self.obs = None

    def streaming(self):
        """True / False, or None when OBS can't be reached."""
        for _ in range(2):
            try:
                if self.obs is None:
                    self.obs = acr.OBS(timeout=5)
                return bool(self.obs.call("GetStreamStatus").get("outputActive"))
            except Exception:
                try:
                    if self.obs is not None:
                        self.obs.close()
                except Exception:
                    pass
                self.obs = None
        return None


AUTO_EXPORT = [False]       # main(): only the real server (default port), not a --port test copy


def auto_export():
    """OBS just closed (its scene files are saved): copy this setup into obs-templates (export_setup.py), so
    the installer - and a new PC - always get the setup as you left it. No manual step."""
    if load_settings().get("auto_export") is False:
        return
    try:
        r = subprocess.run([sys.executable, "-I", os.path.join(ROOT, "export_setup.py")], cwd=ROOT,
                           capture_output=True, text=True, timeout=180, creationflags=0x08000000)
        for line in (r.stdout or "").splitlines():
            if line.strip():
                log("templates: " + line.strip())
    except Exception as e:
        log("templates: export failed " + short(e))


def look_up_youtube():
    b = stream_sync.youtube_live()
    if b and b.get("video_id") and (b.get("live") or b.get("upcoming")):
        return b["video_id"], ("live" if b["live"] else "upcoming"), b.get("title", "")
    return "", "", ""


def watcher():
    link = ObsLink()
    checked, first, unreachable_since = 0.0, True, None
    while True:
        streaming = link.streaming()
        now = time.time()
        if streaming is None:
            unreachable_since = unreachable_since or now
            if not obs_running() or now - unreachable_since > 600:
                log("OBS is closed - chat server stops")
                if AUTO_EXPORT[0] and not obs_running():
                    auto_export()
                os._exit(0)
            time.sleep(5)
            continue
        unreachable_since = None
        with LOCK:
            was = STATE["streaming"]
            if streaming and not was:
                log("stream started - looking for the live YouTube broadcast")
                STATE.update(video_id="", state="waiting", title="")
                checked = 0.0
            elif was and not streaming:
                log("stream stopped")
                STATE["state"] = "ended" if STATE["video_id"] else "offline"
            STATE["streaming"] = streaming
            have = STATE["video_id"] and STATE["state"] == "live"
        due = first or (streaming and now - checked >= (300 if have else 15))
        if due:
            checked, first = now, False
            vid, state, title = look_up_youtube()
            with LOCK:
                if vid:
                    if (vid, state) != (STATE["video_id"], STATE["state"]):
                        log("YouTube chat: %s broadcast %s '%s'" % (state, vid, title))
                    STATE.update(video_id=vid, state=state, title=title)
                elif not streaming and STATE["state"] not in ("ended",):
                    STATE["state"] = "offline"
        time.sleep(5)


# ---------------------------------------------------------------- the web server
class Handler(http.server.BaseHTTPRequestHandler):
    def _send(self, code, body, ctype):
        data = body.encode("utf-8") if isinstance(body, str) else body
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("Access-Control-Allow-Origin", "*")
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        path, _, query = self.path.partition("?")
        if path in ("/", "/index.html"):
            try:
                page = open(PAGE, encoding="utf-8").read()
            except OSError as e:
                return self._send(500, "live_chat.html missing: %s" % e, "text/plain; charset=utf-8")
            st = load_settings()
            brand = st.get("brand") or "ADVANCE OBS"
            page = page.replace("__KICK__", json.dumps(kick_channel())).replace("__BRAND__", json.dumps(brand))
            # no YouTube channel / Kick channel in settings.json: the dock shows how to add them (and how to hide it)
            page = page.replace("__YTSET__", json.dumps(bool((st.get("youtube_channel") or "").strip())))
            # which chats the dock shows (installer: YouTube / Kick ticks + "chat in the Live Chat panel")
            both = st.get("live_chat", True) is not False
            page = page.replace("__YTCHAT__", json.dumps(st.get("youtube") is not False and
                                                         st.get("live_chat_youtube", both) is not False))
            page = page.replace("__KICKCHAT__", json.dumps(st.get("kick") is not False and
                                                           st.get("live_chat_kick", both) is not False))
            page = page.replace("__ROOT__", json.dumps(ROOT))
            return self._send(200, page, "text/html; charset=utf-8")
        if path == "/live.json":
            with LOCK:
                s = dict(STATE)
                s.update(STATS)
                s["start"] = dict(STATS["start"])
            s["kick"] = kick_channel()
            # a new server or an edited page: the open dock / stream overlay reloads itself
            # (settings.json too: new channels from the installer show up without restarting OBS)
            s["rev"] = "%s-%d" % (STARTED, max([os.path.getmtime(f) for f in (PAGE, OVERLAY, SETTINGS_FILE)
                                                if os.path.exists(f)] or [0]))
            q = urllib.parse.parse_qs(query)
            tv, tk = (q.get("v") or [""])[0].strip(), (q.get("kick") or [""])[0].strip().lower()
            if (tv or tk) and re.fullmatch(r"[\w-]{0,64}", tv) and re.fullmatch(r"[\w-]{0,64}", tk):
                s.update(test_stats(tv, tk))
            return self._send(200, json.dumps(s), "application/json")
        if path == "/live_subs.html":   # for testing in a browser; OBS opens the file itself
            try:
                return self._send(200, open(OVERLAY, encoding="utf-8").read(), "text/html; charset=utf-8")
            except OSError as e:
                return self._send(500, "live_subs.html missing: %s" % e, "text/plain; charset=utf-8")
        if path == "/ping":
            return self._send(200, "ok", "text/plain")
        return self._send(404, "not found", "text/plain")

    def log_message(self, *a):
        pass


class Server(http.server.ThreadingHTTPServer):
    allow_reuse_address = False   # on Windows "reuse" would let a 2nd copy share the port
    daemon_threads = True


def check(argv):
    vid, state, title = look_up_youtube()
    print("YouTube:", "%s %s '%s'" % (state, vid, title) if vid else "nothing live/upcoming on the channel")
    vid = argv[2] if len(argv) > 2 else (vid if state == "live" else "")
    if vid:
        print("  watching now (%s): %s" % (vid, youtube_viewers(vid)))
    y = youtube_subs()
    print("  subscribers:", "%s (%s)" % (y[1], "exact" if y[2] else "rounded by YouTube") if y else "?")
    slug = kick_channel()
    print("Kick   :", slug or "(settings.json has no kick_channel)")
    if slug:
        k = kick_stats(slug)
        print("  live: %s, watching now: %s, followers: %s, paid subs: %s (Kick API %s)" % (
            k.get("live"), k.get("viewers"), k.get("followers"), k.get("subs", "?"),
            "on" if KICK["token"] else "off"))
    return 0


def main(argv):
    if len(argv) > 1 and argv[1] == "check":
        return check(argv)
    port = int(argv[argv.index("--port") + 1]) if "--port" in argv else PORT
    try:
        srv = Server(("127.0.0.1", port), Handler)
    except OSError:
        return 0   # already running
    AUTO_EXPORT[0] = port == PORT
    log("chat server on http://localhost:%d (YouTube + Kick '%s', viewers + subs)" % (port, kick_channel()))
    threading.Thread(target=watcher, daemon=True).start()
    threading.Thread(target=stats_watcher, daemon=True).start()
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
