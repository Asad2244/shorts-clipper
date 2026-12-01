"""Optional YouTube upload through the official YouTube Data API (OAuth 2.0 loopback + PKCE).
The user connects their own account in Google's own sign-in page; the app never sees the password.
Tokens stay on this PC. One upload happens only when the user presses the button for that clip.
Pure standard library (no extra packages)."""
import os, json, time, base64, hashlib, secrets, threading, webbrowser, urllib.request, urllib.parse, urllib.error
from http.server import BaseHTTPRequestHandler, HTTPServer

HOME = os.path.expanduser("~")
STORE = os.path.join(HOME, ".shorts_clipper_youtube.json")
SCOPE = "https://www.googleapis.com/auth/youtube.upload"
AUTH_URL = os.environ.get("SC_YT_AUTH", "https://accounts.google.com/o/oauth2/v2/auth")
TOKEN_URL = os.environ.get("SC_YT_TOKEN", "https://oauth2.googleapis.com/token")
UPLOAD_URL = os.environ.get("SC_YT_UPLOAD", "https://www.googleapis.com/upload/youtube/v3/videos")
REVOKE_URL = os.environ.get("SC_YT_REVOKE", "https://oauth2.googleapis.com/revoke")


def _load():
    try: return json.load(open(STORE, encoding="utf-8"))
    except Exception: return {}


def _save(d):
    with open(STORE, "w", encoding="utf-8") as f: json.dump(d, f)
    try: os.chmod(STORE, 0o600)
    except OSError: pass


def read_client_file(path):
    """Google's downloaded 'client_secret_*.json' (OAuth client of type Desktop app)."""
    d = json.load(open(path, encoding="utf-8"))
    c = d.get("installed") or d.get("web") or {}
    if not c.get("client_id"):
        raise ValueError("This is not a Google OAuth client file (needs 'installed' > client_id).")
    return {"client_id": c["client_id"], "client_secret": c.get("client_secret", "")}


def status():
    d = _load()
    return {"client": bool(d.get("client_id")), "connected": bool(d.get("refresh_token"))}


def set_client(path):
    c = read_client_file(path)
    d = _load(); d.update(c); d.pop("refresh_token", None); d.pop("access_token", None); _save(d)
    return status()


def _post(url, data):
    req = urllib.request.Request(url, data=urllib.parse.urlencode(data).encode(), headers={"Content-Type": "application/x-www-form-urlencoded"})
    try:
        with urllib.request.urlopen(req, timeout=60) as r: return json.loads(r.read())
    except urllib.error.HTTPError as e:
        raise RuntimeError("Google said: " + e.read().decode("utf-8", "replace")[:300])


def connect(timeout=240):
    """Opens Google's sign-in in the browser and waits for the redirect on 127.0.0.1."""
    d = _load()
    if not d.get("client_id"): raise RuntimeError("Choose your Google OAuth client file first.")
    verifier = secrets.token_urlsafe(64)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    state = secrets.token_urlsafe(16)
    box = {}

    class H(BaseHTTPRequestHandler):
        def log_message(self, *a): pass
        def do_GET(self):
            q = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
            if q.get("state", [""])[0] == state and ("code" in q or "error" in q):
                box["code"] = q.get("code", [""])[0]; box["error"] = q.get("error", [""])[0]
                body = b"<html><body style='font-family:sans-serif;background:#07080c;color:#fff;text-align:center;padding-top:80px'><h2>Connected. You can close this tab.</h2></body></html>"
            else:
                body = b"ignored"
            self.send_response(200); self.send_header("Content-Type", "text/html"); self.send_header("Content-Length", str(len(body)))
            self.end_headers(); self.wfile.write(body)

    srv = HTTPServer(("127.0.0.1", 0), H)
    redirect = f"http://127.0.0.1:{srv.server_address[1]}"
    params = {"client_id": d["client_id"], "redirect_uri": redirect, "response_type": "code", "scope": SCOPE,
              "code_challenge": challenge, "code_challenge_method": "S256", "state": state, "access_type": "offline", "prompt": "consent"}
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    webbrowser.open(AUTH_URL + "?" + urllib.parse.urlencode(params))
    t0 = time.time()
    while "code" not in box and "error" not in box and time.time() - t0 < timeout: time.sleep(0.5)
    srv.shutdown()
    if box.get("error") or not box.get("code"): raise RuntimeError("Sign-in was cancelled or timed out.")
    tok = _post(TOKEN_URL, {"client_id": d["client_id"], "client_secret": d.get("client_secret", ""), "code": box["code"], "code_verifier": verifier,
                            "redirect_uri": redirect, "grant_type": "authorization_code"})
    d["refresh_token"] = tok.get("refresh_token") or d.get("refresh_token")
    d["access_token"] = tok.get("access_token"); d["expires_at"] = time.time() + int(tok.get("expires_in", 3000)) - 60
    if not d["refresh_token"]: raise RuntimeError("Google did not return a refresh token. Try again.")
    _save(d)
    return status()


def disconnect():
    d = _load()
    tok = d.get("refresh_token")
    if tok:
        try: _post(REVOKE_URL, {"token": tok})
        except Exception: pass
    for k in ("refresh_token", "access_token", "expires_at"): d.pop(k, None)
    _save(d)
    return status()


def _access():
    d = _load()
    if not d.get("refresh_token"): raise RuntimeError("Connect your YouTube account first.")
    if d.get("access_token") and d.get("expires_at", 0) > time.time(): return d["access_token"]
    tok = _post(TOKEN_URL, {"client_id": d["client_id"], "client_secret": d.get("client_secret", ""), "refresh_token": d["refresh_token"], "grant_type": "refresh_token"})
    d["access_token"] = tok["access_token"]; d["expires_at"] = time.time() + int(tok.get("expires_in", 3000)) - 60
    _save(d)
    return d["access_token"]


def upload(path, title, description, hashtags, privacy="private", progress=None):
    """Resumable upload of one video. privacy: private | unlisted | public (Google may force 'private'
    for API projects that have not passed their audit)."""
    if privacy not in ("private", "unlisted", "public"): privacy = "private"
    tags = [h.lstrip("#") for h in (hashtags or "").split() if h.startswith("#")][:15]
    meta = {"snippet": {"title": (title or "Short")[:100], "description": (description or "")[:4900], "tags": tags, "categoryId": "20"},
            "status": {"privacyStatus": privacy, "selfDeclaredMadeForKids": False}}
    size = os.path.getsize(path)
    tok = _access()
    req = urllib.request.Request(UPLOAD_URL + "?uploadType=resumable&part=snippet,status", data=json.dumps(meta).encode(), method="POST",
                                 headers={"Authorization": "Bearer " + tok, "Content-Type": "application/json; charset=UTF-8",
                                          "X-Upload-Content-Length": str(size), "X-Upload-Content-Type": "video/mp4"})
    try:
        with urllib.request.urlopen(req, timeout=60) as r: loc = r.headers["Location"]
    except urllib.error.HTTPError as e:
        raise RuntimeError("YouTube refused the upload: " + e.read().decode("utf-8", "replace")[:300])
    sent, chunk = 0, 4 * 1024 * 1024
    with open(path, "rb") as f:
        while True:
            data = f.read(chunk)
            if not data: break
            end = sent + len(data) - 1
            put = urllib.request.Request(loc, data=data, method="PUT", headers={"Content-Length": str(len(data)), "Content-Range": f"bytes {sent}-{end}/{size}", "Content-Type": "video/mp4"})
            try:
                with urllib.request.urlopen(put, timeout=300) as r:
                    body = r.read(); code = r.status
            except urllib.error.HTTPError as e:
                if e.code == 308: body, code = b"", 308
                else: raise RuntimeError("Upload failed: " + e.read().decode("utf-8", "replace")[:300])
            sent += len(data)
            if progress: progress(sent / size)
            if code in (200, 201):
                v = json.loads(body or b"{}")
                return {"id": v.get("id"), "url": "https://youtu.be/" + str(v.get("id")), "privacy": v.get("status", {}).get("privacyStatus", privacy)}
    raise RuntimeError("Upload did not finish.")
