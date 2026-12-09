"""ADVANCE OBS - "Live Chat" dock: YouTube live chat (top) + Kick chat (bottom) in one OBS dock.

Why a tiny local web server: YouTube only shows its live chat inside another page when that page comes
from a real web address and says so (embed_domain=localhost). A local file is refused (blank chat).
So this server (http://localhost:53691, reachable from THIS PC only) serves the dock page.
The OBS dock opens Live-Chat\\live_chat_dock.html (a local file); it waits for this server, then loads it.

Started hidden by intro_outro_controls.lua when OBS loads its scripts. It quits by itself when OBS
closes. Only one copy runs: if the port is taken it is already running and this copy just exits.

YouTube half: follows your live broadcast by itself. While OBS is streaming it asks YouTube what is
live/upcoming on your channel (the same check as Stream-Sync\\stream_sync.py, settings.json
"youtube_channel") every 15 s until found, then every 5 min. When OBS is not streaming, YouTube is
asked only once (when the server starts), so nothing is fetched in the background.
Kick half: kick.com's own popout chat for settings.json "kick_channel" (your Kick channel name).

    python chat_server.py          run it (normally OBS does this)
    python chat_server.py check    print what the dock would show right now, then exit
Test page with any live YouTube video: http://localhost:53691/?v=VIDEO_ID
Only the Python standard library is used.
"""
import http.server, importlib.util, json, os, re, subprocess, sys, threading, time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
PORT = 53691
PAGE = os.path.join(HERE, "live_chat.html")
LOG_FILE = os.path.join(HERE, "chat_server.log")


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


def load_settings():
    try:
        with open(os.path.join(ROOT, "settings.json"), encoding="utf-8-sig") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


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

STATE = {"video_id": "", "state": "offline", "title": "", "streaming": False}
LOCK = threading.Lock()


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
        path = self.path.split("?", 1)[0]
        if path in ("/", "/index.html"):
            try:
                page = open(PAGE, encoding="utf-8").read()
            except OSError as e:
                return self._send(500, "live_chat.html missing: %s" % e, "text/plain; charset=utf-8")
            brand = load_settings().get("brand") or "ADVANCE OBS"
            page = page.replace("__KICK__", json.dumps(kick_channel())).replace("__BRAND__", json.dumps(brand))
            return self._send(200, page, "text/html; charset=utf-8")
        if path == "/live.json":
            with LOCK:
                s = dict(STATE)
            s["kick"] = kick_channel()
            return self._send(200, json.dumps(s), "application/json")
        if path == "/ping":
            return self._send(200, "ok", "text/plain")
        return self._send(404, "not found", "text/plain")

    def log_message(self, *a):
        pass


class Server(http.server.ThreadingHTTPServer):
    allow_reuse_address = False   # on Windows "reuse" would let a 2nd copy share the port
    daemon_threads = True


def main(argv):
    if len(argv) > 1 and argv[1] == "check":
        vid, state, title = look_up_youtube()
        print("YouTube:", "%s %s '%s'" % (state, vid, title) if vid else "nothing live/upcoming on the channel")
        print("Kick   :", kick_channel() or "(settings.json has no kick_channel)")
        return 0
    try:
        srv = Server(("127.0.0.1", PORT), Handler)
    except OSError:
        return 0   # already running
    log("chat server on http://localhost:%d (YouTube + Kick '%s')" % (PORT, kick_channel()))
    threading.Thread(target=watcher, daemon=True).start()
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
