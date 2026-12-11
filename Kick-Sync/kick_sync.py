"""ADVANCE OBS - copy the OBS (YouTube "Manage Broadcast") title to Kick.

One point of reference: you type the title once in OBS -> Manage Broadcast. When you click
Start Streaming, intro_outro_controls.lua runs  `pythonw kick_sync.py sync <title-file> <category>`
and this script sets the same title + category on Kick through Kick's official API.

Files next to this script:
  kick_app.json     YOUR Kick app: {"client_id": "...", "client_secret": "..."}  (you paste these)
  kick_tokens.json  made by `auth`: the login token for your Kick channel (keep private)
  kick_sync.log     what happened on each stream (no secrets are written here)

One-time setup:  python kick_sync.py auth     (opens Kick in the browser, you click Allow)
Manual test:     python kick_sync.py test "GTA 6 | test title"
Only the Python standard library is used.
"""
import base64, hashlib, http.server, json, os, secrets, sys, threading, time, urllib.parse, urllib.request, webbrowser

HERE = os.path.dirname(os.path.abspath(__file__))
APP_FILE = os.path.join(HERE, "kick_app.json")
TOKEN_FILE = os.path.join(HERE, "kick_tokens.json")
CACHE_FILE = os.path.join(HERE, "kick_categories_cache.json")
LOG_FILE = os.path.join(HERE, "kick_sync.log")

ID_HOST = "https://id.kick.com"
API_HOST = "https://api.kick.com"
REDIRECT_PORT = 53682
REDIRECT_URI = f"http://localhost:{REDIRECT_PORT}/callback"
SCOPES = "user:read channel:read channel:write"
UA = "advance-obs-kick-sync/1.0"
MAX_TITLE = 140  # Kick's title box limit


def log(msg):
    line = time.strftime("%Y-%m-%d %H:%M:%S ") + msg
    try:
        with open(LOG_FILE, "a", encoding="utf-8") as f:
            f.write(line + "\n")
        # keep the log small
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
        raise SystemExit("kick_app.json has no client_id / client_secret yet - paste them in from kick.com/settings/developer")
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


def store_tokens(tok):
    tok = dict(tok)
    tok["expires_at"] = int(time.time()) + int(tok.get("expires_in") or 3600)
    save_json(TOKEN_FILE, tok)
    return tok


def access_token():
    tok = load_json(TOKEN_FILE)
    if not tok or not tok.get("refresh_token"):
        raise SystemExit("Not logged in to Kick yet - run Kick-Sync\\Setup-Kick-Sync.bat once")
    if tok.get("expires_at", 0) - 120 > time.time():
        return tok["access_token"]
    cid, sec = app_creds()
    st, res = api("POST", ID_HOST + "/oauth/token", {
        "grant_type": "refresh_token", "client_id": cid, "client_secret": sec,
        "refresh_token": tok["refresh_token"]}, form=True)
    if st != 200 or not res or not res.get("access_token"):
        raise SystemExit(f"Kick login expired ({st}: {res and res.get('message') or res}) - run Setup-Kick-Sync.bat again")
    return store_tokens(res)["access_token"]


def cmd_auth():
    cid, sec = app_creds()
    verifier = secrets.token_urlsafe(64)[:96]
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    state = secrets.token_urlsafe(16)
    got = {}

    class H(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            q = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
            if urllib.parse.urlparse(self.path).path != "/callback":
                self.send_response(404); self.end_headers(); return
            got["code"] = (q.get("code") or [""])[0]
            got["state"] = (q.get("state") or [""])[0]
            got["error"] = (q.get("error") or [""])[0]
            ok = got["code"] and got["state"] == state
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.end_headers()
            msg = "Kick is connected to OBS. You can close this tab." if ok else "Kick login failed - close this tab and try again."
            self.wfile.write(f"<html><body style='font-family:sans-serif;background:#111;color:#53fc18'><h2>{msg}</h2></body></html>".encode())

        def log_message(self, *a):
            pass

    class Srv(http.server.HTTPServer):
        allow_reuse_address = False  # a leftover login window must not steal Kick's reply
    try:
        srv = Srv(("localhost", REDIRECT_PORT), H)
    except OSError:
        raise SystemExit(f"Port {REDIRECT_PORT} is busy - another Kick login is still open. Close it and try again.")
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    url = ID_HOST + "/oauth/authorize?" + urllib.parse.urlencode({
        "response_type": "code", "client_id": cid, "redirect_uri": REDIRECT_URI, "scope": SCOPES,
        "code_challenge": challenge, "code_challenge_method": "S256", "state": state})
    print("Opening Kick in your browser - log in if asked, then click Allow.")
    brave = "C:/Program Files/BraveSoftware/Brave-Browser/Application/brave.exe"
    if os.path.exists(brave):  # user's browser
        import subprocess
        subprocess.Popen([brave, url])
    else:
        webbrowser.open(url)
    deadline = time.time() + 300
    while "code" not in got and time.time() < deadline:
        time.sleep(0.3)
    srv.shutdown()
    if not got.get("code") or got.get("state") != state:
        raise SystemExit("Did not get permission from Kick (" + (got.get("error") or "timed out") + ")")
    st, res = api("POST", ID_HOST + "/oauth/token", {
        "grant_type": "authorization_code", "client_id": cid, "client_secret": sec,
        "redirect_uri": REDIRECT_URI, "code_verifier": verifier, "code": got["code"]}, form=True)
    if st != 200 or not res or not res.get("access_token"):
        raise SystemExit(f"Kick refused the login ({st}: {res and res.get('message') or res})")
    store_tokens(res)
    st, ch = api("GET", API_HOST + "/public/v1/channels", headers={"Authorization": "Bearer " + res["access_token"]})
    slug = ""
    if st == 200 and ch and ch.get("data"):
        d = ch["data"][0]
        slug = d.get("slug", "")
        cur = d.get("stream_title") or (d.get("stream") or {}).get("title") or ""
        print(f"Connected to Kick channel '{slug}'. Current title: {cur}")
    log(f"auth ok, channel '{slug}'")
    print("Done. From now on Start Streaming copies your OBS title to Kick.")


def category_id(token, name):
    name = (name or "").strip()
    if not name:
        return None
    cache = load_json(CACHE_FILE, {}) or {}
    if name.lower() in cache:
        return cache[name.lower()]
    st, res = api("GET", API_HOST + "/public/v2/categories?" + urllib.parse.urlencode({"name": name, "limit": 25}),
                   headers={"Authorization": "Bearer " + token})
    items = (res or {}).get("data") or [] if st == 200 else []
    if st != 200 or not items:  # older search endpoint as a fallback
        st, res = api("GET", API_HOST + "/public/v1/categories?" + urllib.parse.urlencode({"q": name}),
                       headers={"Authorization": "Bearer " + token})
        items = (res or {}).get("data") or [] if st == 200 else []
    pick = next((c for c in items if (c.get("name") or "").lower() == name.lower()), None)
    if pick is None and items:
        pick = items[0]
    if pick is None:
        log(f"category '{name}' not found on Kick, title only")
        return None
    cache[name.lower()] = pick["id"]
    save_json(CACHE_FILE, cache)
    log(f"category '{name}' -> Kick '{pick.get('name')}' (id {pick['id']})")
    return pick["id"]


def set_info(title, category, tags=None):
    title = " ".join((title or "").split())[:MAX_TITLE]
    if not title:
        log("no title in OBS (Manage Broadcast) - Kick title left as it is")
        return False
    token = access_token()
    body = {"stream_title": title}
    cid = category_id(token, category)
    if cid:
        body["category_id"] = cid
    if tags:
        body["custom_tags"] = list(tags)[:10]
    st, res = api("PATCH", API_HOST + "/public/v1/channels", body, headers={"Authorization": "Bearer " + token})
    # Kick refused something (e.g. a tag it doesn't like): the title matters most, so try again
    # without the tags, then without the category
    for drop in ("custom_tags", "category_id"):
        if st != 400 or drop not in body:
            continue
        log(f"Kick refused the update ({res and res.get('message') or res}) - trying again without the "
            + ("tags " + str(body[drop]) if drop == "custom_tags" else f"category '{category}'"))
        body.pop(drop)
        st, res = api("PATCH", API_HOST + "/public/v1/channels", body, headers={"Authorization": "Bearer " + token})
    if st in (200, 204):
        log(f"Kick updated: title '{title}'" + (f", category '{category}'" if "category_id" in body else "")
            + (f", tags {body['custom_tags']}" if "custom_tags" in body else ""))
        return True
    log(f"Kick update FAILED {st}: {res and res.get('message') or res}")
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
            print("OK" if ok else "FAILED - see kick_sync.log")
        else:  # sync <title-file> <category>  (called by OBS)
            title = open(argv[2], encoding="utf-8").read() if len(argv) > 2 and os.path.exists(argv[2]) else ""
            set_info(title, argv[3] if len(argv) > 3 else "")
    except SystemExit as e:
        if e.code not in (None, 0):
            log("ERROR: " + str(e.code))
            print(e.code)
        return 1
    except Exception as e:  # never crash silently
        log(f"ERROR: {type(e).__name__}: {e}")
        print(f"{type(e).__name__}: {e}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
