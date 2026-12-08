"""ADVANCE OBS - copy the OBS (YouTube "Manage Broadcast") title to Twitch.

Same idea as Kick-Sync: you type the title once in OBS -> Manage Broadcast. When you click
Start Streaming with Twitch ticked, intro_outro_controls.lua runs
`pythonw twitch_sync.py sync <title-file> <category>` and this sets the same title + game on
Twitch through Twitch's official Helix API.

Files next to this script:
  twitch_app.json     YOUR Twitch app: {"client_id": "...", "client_secret": "..."}  (you paste the secret)
  twitch_tokens.json  made by `auth`: the login token for your Twitch channel (keep private)
  twitch_sync.log     what happened on each stream (no secrets are written here)

One-time setup:  Setup-Twitch-Sync.bat   (opens Twitch in Brave, you click Authorize)
Manual test:     python twitch_sync.py test "GTA 6 | test title"
Only the Python standard library is used.
"""
import http.server, json, os, secrets, subprocess, sys, threading, time, urllib.error, urllib.parse, urllib.request, webbrowser

HERE = os.path.dirname(os.path.abspath(__file__))
APP_FILE = os.path.join(HERE, "twitch_app.json")
TOKEN_FILE = os.path.join(HERE, "twitch_tokens.json")
CACHE_FILE = os.path.join(HERE, "twitch_games_cache.json")
LOG_FILE = os.path.join(HERE, "twitch_sync.log")

ID_HOST = "https://id.twitch.tv"
API_HOST = "https://api.twitch.tv/helix"
REDIRECT_PORT = 53682
REDIRECT_URI = f"http://localhost:{REDIRECT_PORT}/callback"
SCOPES = "channel:manage:broadcast"
UA = "advance-obs-twitch-sync/1.0"
MAX_TITLE = 140  # Twitch title limit
BRAVE = "C:/Program Files/BraveSoftware/Brave-Browser/Application/brave.exe"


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
    except Exception:  # pythonw has no console
        pass


def load_json(path, default=None):
    try:
        with open(path, encoding="utf-8-sig") as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


def save_json(path, data):
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2)
    os.replace(tmp, path)


def app_creds():
    app = load_json(APP_FILE, {}) or {}
    cid, sec = (app.get("client_id") or "").strip(), (app.get("client_secret") or "").strip()
    if not cid or not sec or cid.startswith("PASTE") or sec.startswith("PASTE"):
        raise SystemExit("twitch_app.json has no client_id / client_secret yet - paste them in from dev.twitch.tv/console/apps")
    return cid, sec


def api(method, url, data=None, headers=None, form=False):
    h = {"User-Agent": UA, "Accept": "application/json"}
    if headers:
        h.update(headers)
    body = None
    if data is not None:
        if form:
            body = urllib.parse.urlencode(data).encode()
            h["Content-Type"] = "application/x-www-form-urlencoded"
        else:
            body = json.dumps(data).encode()
            h["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=body, headers=h, method=method)
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            raw = r.read()
            return r.status, (json.loads(raw) if raw.strip() else None)
    except urllib.error.HTTPError as e:
        raw = e.read()
        try:
            return e.code, json.loads(raw)
        except ValueError:
            return e.code, {"message": raw[:300].decode("utf-8", "replace")}


def store_tokens(tok, extra=None):
    tok = dict(tok)
    old = load_json(TOKEN_FILE, {}) or {}
    for k in ("user_id", "login"):  # keep the channel id across refreshes
        if k in old and k not in tok:
            tok[k] = old[k]
    if extra:
        tok.update(extra)
    tok["expires_at"] = int(time.time()) + int(tok.get("expires_in") or 3600)
    save_json(TOKEN_FILE, tok)
    return tok


def session():
    """(access_token, client_id, user_id) - refreshes the token when needed."""
    tok = load_json(TOKEN_FILE)
    if not tok or not tok.get("refresh_token"):
        raise SystemExit("Not logged in to Twitch yet - run Twitch-Sync\\Setup-Twitch-Sync.bat once")
    cid, sec = app_creds()
    if tok.get("expires_at", 0) - 120 <= time.time():
        st, res = api("POST", ID_HOST + "/oauth2/token", {
            "grant_type": "refresh_token", "client_id": cid, "client_secret": sec,
            "refresh_token": tok["refresh_token"]}, form=True)
        if st != 200 or not res or not res.get("access_token"):
            raise SystemExit(f"Twitch login expired ({st}: {res and res.get('message') or res}) - run Setup-Twitch-Sync.bat again")
        tok = store_tokens(res)
    return tok["access_token"], cid, tok.get("user_id")


def cmd_auth():
    cid, sec = app_creds()
    state = secrets.token_urlsafe(16)
    got = {}

    class H(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            u = urllib.parse.urlparse(self.path)
            if u.path != "/callback":
                self.send_response(404); self.end_headers(); return
            q = urllib.parse.parse_qs(u.query)
            got["code"] = (q.get("code") or [""])[0]
            got["state"] = (q.get("state") or [""])[0]
            got["error"] = (q.get("error_description") or q.get("error") or [""])[0]
            ok = got["code"] and got["state"] == state
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.end_headers()
            msg = "Twitch is connected to OBS. You can close this tab." if ok else "Twitch login failed - close this tab and try again."
            self.wfile.write(f"<html><body style='font-family:sans-serif;background:#18181b;color:#bf94ff'><h2>{msg}</h2></body></html>".encode())

        def log_message(self, *a):
            pass

    class Srv(http.server.HTTPServer):
        allow_reuse_address = False  # a leftover login window must not steal Twitch's reply
    try:
        srv = Srv(("localhost", REDIRECT_PORT), H)
    except OSError:
        raise SystemExit(f"Port {REDIRECT_PORT} is busy - another login window is still open. Close it and try again.")
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    url = ID_HOST + "/oauth2/authorize?" + urllib.parse.urlencode({
        "response_type": "code", "client_id": cid, "redirect_uri": REDIRECT_URI,
        "scope": SCOPES, "state": state, "force_verify": "true"})
    print("Opening Twitch in Brave - log in if asked, then click Authorize.")
    if os.path.exists(BRAVE):
        subprocess.Popen([BRAVE, url])
    else:
        webbrowser.open(url)
    deadline = time.time() + 300
    while "code" not in got and time.time() < deadline:
        time.sleep(0.3)
    srv.shutdown()
    if not got.get("code") or got.get("state") != state:
        raise SystemExit("Did not get permission from Twitch (" + (got.get("error") or "timed out") + ")")
    st, res = api("POST", ID_HOST + "/oauth2/token", {
        "grant_type": "authorization_code", "client_id": cid, "client_secret": sec,
        "redirect_uri": REDIRECT_URI, "code": got["code"]}, form=True)
    if st != 200 or not res or not res.get("access_token"):
        raise SystemExit(f"Twitch refused the login ({st}: {res and res.get('message') or res})")
    st, me = api("GET", API_HOST + "/users", headers={"Authorization": "Bearer " + res["access_token"], "Client-Id": cid})
    if st != 200 or not me or not me.get("data"):
        raise SystemExit(f"Could not read your Twitch channel ({st})")
    user = me["data"][0]
    store_tokens(res, {"user_id": user["id"], "login": user.get("login", "")})
    st, ch = api("GET", API_HOST + "/channels?" + urllib.parse.urlencode({"broadcaster_id": user["id"]}),
                 headers={"Authorization": "Bearer " + res["access_token"], "Client-Id": cid})
    cur = ch["data"][0] if st == 200 and ch and ch.get("data") else {}
    print(f"Connected to Twitch channel '{user.get('login')}'. Current title: {cur.get('title', '')} | game: {cur.get('game_name', '')}")
    log(f"auth ok, channel '{user.get('login')}'")
    print("Done. From now on Start Streaming copies your OBS title to Twitch.")


def game_id(token, cid, name):
    name = (name or "").strip()
    if not name:
        return None, None
    cache = load_json(CACHE_FILE, {}) or {}
    if name.lower() in cache:
        g = cache[name.lower()]
        return g["id"], g["name"]
    h = {"Authorization": "Bearer " + token, "Client-Id": cid}
    st, res = api("GET", API_HOST + "/games?" + urllib.parse.urlencode({"name": name}), headers=h)
    items = (res or {}).get("data") or [] if st == 200 else []
    if not items:  # not an exact name: search
        st, res = api("GET", API_HOST + "/search/categories?" + urllib.parse.urlencode({"query": name, "first": 10}), headers=h)
        items = (res or {}).get("data") or [] if st == 200 else []
    pick = next((g for g in items if (g.get("name") or "").lower() == name.lower()), None) or (items[0] if items else None)
    if pick is None:
        log(f"game '{name}' not found on Twitch, title only")
        return None, None
    cache[name.lower()] = {"id": pick["id"], "name": pick.get("name", name)}
    save_json(CACHE_FILE, cache)
    log(f"game '{name}' -> Twitch '{pick.get('name')}' (id {pick['id']})")
    return pick["id"], pick.get("name", name)


def set_info(title, category, tags=None):
    title = " ".join((title or "").split())[:MAX_TITLE]
    if not title:
        log("no title in OBS (Manage Broadcast) - Twitch title left as it is")
        return False
    token, cid, uid = session()
    if not uid:
        raise SystemExit("Twitch channel id missing - run Setup-Twitch-Sync.bat again")
    body = {"title": title}
    gid, gname = game_id(token, cid, category)
    if gid:
        body["game_id"] = gid
    if tags:
        body["tags"] = list(tags)[:10]
    st, res = api("PATCH", API_HOST + "/channels?" + urllib.parse.urlencode({"broadcaster_id": uid}), body,
                  headers={"Authorization": "Bearer " + token, "Client-Id": cid})
    if st in (200, 204):
        log(f"Twitch updated: title '{title}'" + (f", game '{gname}'" if gid else "") + (f", tags {body['tags']}" if tags else ""))
        return True
    log(f"Twitch update FAILED {st}: {res and res.get('message') or res}")
    return False


def main(argv):
    if len(argv) < 2 or argv[1] not in ("auth", "sync", "test"):
        print(__doc__)
        return 2
    try:
        if argv[1] == "auth":
            cmd_auth()
        elif argv[1] == "test":
            ok = set_info(argv[2] if len(argv) > 2 else "", argv[3] if len(argv) > 3 else "Grand Theft Auto VI")
            print("OK" if ok else "FAILED - see twitch_sync.log")
        else:  # sync <title-file> <category>  (called by OBS)
            title = open(argv[2], encoding="utf-8").read() if len(argv) > 2 and os.path.exists(argv[2]) else ""
            set_info(title, argv[3] if len(argv) > 3 else "")
    except SystemExit as e:
        if e.code not in (None, 0):
            log("ERROR: " + str(e.code))
            print(e.code)
        return 1
    except Exception as e:
        log(f"ERROR: {type(e).__name__}: {e}")
        print(f"{type(e).__name__}: {e}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
