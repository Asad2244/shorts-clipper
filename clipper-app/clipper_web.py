"""Shorts Clipper: modern local web UI (runs only on this PC, opens in an app-style window)."""
import os, sys, json, time, threading, subprocess, secrets, re, webbrowser, shutil
import youtube_upload as yt
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
from urllib.parse import urlparse, parse_qs, unquote, quote

HOME = os.path.expanduser("~")
RUNLOG = os.path.join(HOME, "ShortsClipper-cli.log")
KEYFILE = os.path.join(HOME, ".shorts_clipper_key")
NOWIN = 0x08000000 if os.name == "nt" else 0
TOKEN = secrets.token_urlsafe(16)
STATE = {"proc": None, "out": os.path.join(HOME, "Videos", "ShortsClipper"), "cancelled": False,
         "last_ping": time.time(), "pinged": False, "rc": None, "started": 0.0}

FRIENDLY = [
    ("private video", "This video is private. Use a public link or a file you own."),
    ("sign in to confirm", "YouTube wants a sign-in for this video (age-restricted or blocked). Try another video, or download it and use the file option."),
    ("confirm your age", "This video is age-restricted. Download it yourself and use the file option."),
    ("video unavailable", "This video is unavailable or was removed."),
    ("this live event", "This is a live stream that has not ended. Try again after it finishes."),
    ("unsupported url", "That link is not supported. Use a YouTube or Twitch video link."),
    ("getaddrinfo", "No internet connection. Check your internet and try again."),
    ("urlopen error", "Internet problem. Check your connection and try again."),
    ("http error 403", "The site refused the download. Try again later, or update the app."),
    ("no space left", "Your disk is full. Free some space and try again."),
    ("does not exist", "That video or file was not found. Check the link."),
    ("unable to download webpage", "Could not open that page. Check the link and your internet."),
    ("file was not found", "That file was not found."),
]


def friendly(text):
    low = (text or "").lower()
    for k, msg in FRIENDLY:
        if k in low: return msg
    errs = [l.strip() for l in (text or "").splitlines() if "ERROR" in l]
    return "Something went wrong: " + ((errs[-1] if errs else "unknown error")[:220])


def load_key():
    try: return open(KEYFILE, encoding="utf-8").read().strip()
    except OSError: return ""


def powershell_pick(kind):
    if kind == "file":
        ps = ("Add-Type -AssemblyName System.Windows.Forms; $f=New-Object System.Windows.Forms.OpenFileDialog; "
              "$f.Filter='Video|*.mp4;*.mov;*.mkv;*.webm;*.avi|All|*.*'; if($f.ShowDialog() -eq 'OK'){[Console]::Out.Write($f.FileName)}")
    else:
        ps = ("Add-Type -AssemblyName System.Windows.Forms; $f=New-Object System.Windows.Forms.FolderBrowserDialog; "
              "if($f.ShowDialog() -eq 'OK'){[Console]::Out.Write($f.SelectedPath)}")
    r = subprocess.run(["powershell", "-NoProfile", "-STA", "-Command", ps], capture_output=True, text=True, creationflags=NOWIN)
    return r.stdout.strip()


YTJOB = {"running": False, "progress": 0.0, "msg": "", "url": "", "name": ""}


def yt_status():
    st = yt.status(); st["job"] = dict(YTJOB); return st


def yt_connect_bg():
    def go():
        YTJOB.update(running=True, msg="Waiting for Google sign-in in your browser…", url="", name="")
        try: yt.connect(); YTJOB["msg"] = "Connected."
        except Exception as e: YTJOB["msg"] = "Could not connect: " + str(e)[:200]
        YTJOB["running"] = False
    if not YTJOB["running"]: threading.Thread(target=go, daemon=True).start()


def yt_upload_bg(name, privacy):
    if YTJOB["running"]: return {"error": "Another upload is running."}
    if not re.fullmatch(r"clip\d\d\.mp4", name or ""): return {"error": "Bad clip name."}
    f = os.path.join(STATE["out"], name)
    if not os.path.exists(f): return {"error": "Clip not found."}
    try: seo = json.load(open(os.path.join(STATE["out"], name.replace(".mp4", ".seo.json")), encoding="utf-8"))
    except Exception: seo = {"title": name, "description": "", "hashtags": "#shorts"}
    def go():
        YTJOB.update(running=True, progress=0.0, msg="Uploading " + name + "…", url="", name=name)
        try:
            r = yt.upload(f, seo.get("title"), seo.get("description"), seo.get("hashtags"), privacy, progress=lambda p: YTJOB.update(progress=p))
            YTJOB.update(msg="Uploaded (" + r["privacy"] + "). Open it in YouTube Studio to check.", url=r["url"], progress=1.0)
        except Exception as e:
            YTJOB["msg"] = "Upload failed: " + str(e)[:250]
        YTJOB["running"] = False
    threading.Thread(target=go, daemon=True).start()
    return {"ok": True}


def running():
    p = STATE["proc"]
    return p is not None and p.poll() is None


def start(cfg):
    if running(): return {"error": "Already running"}
    out = cfg.get("out") or STATE["out"]
    links = [l.strip().strip('"') for l in (cfg.get("links") or "").splitlines() if l.strip() and not l.strip().startswith("#")]
    STATE["batch"] = bool(links)
    if links:
        os.makedirs(out, exist_ok=True)
        lf = os.path.join(out, "links.txt")
        open(lf, "w", encoding="utf-8").write("\n".join(links) + "\n")
        src_args = ["--batch", lf, "--out", out, "--per-day", str(max(1, min(10, int(cfg.get("perday", 3)))))]
        if cfg.get("upload"): src_args += ["--upload"]
    else:
        src = (cfg.get("src") or "").strip().strip('"')
        if not src: return {"error": "Paste a link or choose a video file first."}
        src_args = [src, "--out", out]
    STATE["out"] = out
    args = src_args + ["--len", str(int(cfg.get("len", 30))), "--max", str(int(cfg.get("max", 5))),
            "--lang", cfg.get("lang", "auto"), "--mode", "crop" if cfg.get("mode") == "crop" else "blur",
            "--model", cfg.get("model", "auto")]
    if not cfg.get("enh", True): args += ["--no-enhance"]
    if cfg.get("rank"): args += ["--rank"]
    if cfg.get("hd"): args += ["--hd"]
    if cfg.get("tighten"): args += ["--tighten"]
    key = (cfg.get("key") or "").strip()
    if key:
        args += ["--gemini-key", key]
        try: open(KEYFILE, "w", encoding="utf-8").write(key)
        except OSError: pass
    cmd = [sys.executable, "--cli"] + args if getattr(sys, "frozen", False) else [sys.executable, os.path.abspath(sys.argv[0]), "--cli"] + args
    try: os.remove(RUNLOG)
    except OSError: pass
    STATE.update(cancelled=False, rc=None, started=time.time())
    STATE["proc"] = subprocess.Popen(cmd, creationflags=NOWIN)
    return {"ok": True}


def cancel():
    if running():
        STATE["cancelled"] = True
        subprocess.run(["taskkill", "/PID", str(STATE["proc"].pid), "/T", "/F"], creationflags=NOWIN, capture_output=True)
    return {"ok": True}


def status():
    try: txt = open(RUNLOG, encoding="utf-8", errors="replace").read()
    except OSError: txt = ""
    lines = [l for l in txt.replace("\r", "\n").splitlines() if l.strip() and not l.startswith("[download]")
             and not l.startswith("[youtube]") and not l.startswith("[info]") and "Traceback" not in l and not l.startswith("  ")]
    run = running()
    st = {"running": run, "elapsed": int(time.time() - STATE["started"]) if STATE["started"] else 0, "stage": 0, "total": 0, "done": 0}
    m = re.findall(r"\[(\d)/4\]", txt)
    st["stage"] = int(m[-1]) if m else 0
    dl = re.findall(r"Downloading (\d+) clips", txt)
    st["total"] = int(dl[-1]) if dl else 0
    st["done"] = len(re.findall(r"done -> ", txt))
    st["lines"] = lines[-14:]
    st["message"] = ""
    st["finished"] = False
    st["batch"] = bool(STATE.get("batch"))
    if st["batch"]:
        bm = re.findall(r"=== \[(\d+)/(\d+)\]", txt)
        st["bn"], st["bt"] = (int(bm[-1][0]), int(bm[-1][1])) if bm else (0, 0)
        if STATE["proc"] is not None and not run:
            rc = STATE["proc"].returncode
            if STATE["cancelled"]: st["message"] = "Cancelled."
            elif rc == 0:
                st["finished"] = True
                st["message"] = "Done! Press 'Open folder': queue_report.csv has every clip's title, description, tags and suggested time. " + (" ".join(re.findall(r"\d+ link\(s\) failed[^\n]*", txt)[-1:]))
            else: st["message"] = friendly(txt)
        st["clips"] = []
        return st
    if STATE["proc"] is not None and not run:
        rc = STATE["proc"].returncode
        if STATE["cancelled"]: st["message"] = "Cancelled."
        elif rc == 0: st["finished"] = True; st["message"] = "Done!"
        else: st["message"] = friendly(txt)
        st["clips"] = clips_list()
    else:
        st["clips"] = clips_list() if st["done"] else []
    return st


def clips_list():
    d = STATE["out"]
    res = []
    try: logtxt = open(RUNLOG, encoding="utf-8", errors="replace").read()
    except OSError: logtxt = ""
    for n in range(1, 40):
        f = os.path.join(d, f"clip{n:02d}.mp4")
        if os.path.exists(f) and re.search(r"done -> .*clip%02d\.mp4" % n, logtxt):
            res.append({"name": f"clip{n:02d}.mp4", "mb": round(os.path.getsize(f) / 1048576, 1)})
            try: res[-1]["seo"] = json.load(open(os.path.join(d, f"clip{n:02d}.seo.json"), encoding="utf-8"))
            except Exception: pass
    try:
        meta = json.load(open(os.path.join(d, "clips.json"), encoding="utf-8"))
        for r, c in zip(res, meta): r["start"] = c.get("start"); r["end"] = c.get("end")
    except Exception:
        pass
    return res


class H(BaseHTTPRequestHandler):
    def log_message(self, *a): pass

    def _ok(self, body, ctype="application/json", code=200, extra=None):
        b = body if isinstance(body, bytes) else body.encode("utf-8")
        self.send_response(code); self.send_header("Content-Type", ctype); self.send_header("Content-Length", str(len(b)))
        self.send_header("Cache-Control", "no-store")
        for k, v in (extra or {}).items(): self.send_header(k, v)
        self.end_headers(); self.wfile.write(b)

    def _guard(self):
        host = self.headers.get("Host", "")
        if not (host.startswith("127.0.0.1") or host.startswith("localhost")): self._ok("{}", code=403); return False
        q = parse_qs(urlparse(self.path).query)
        if q.get("t", [""])[0] != TOKEN and self.headers.get("X-Token") != TOKEN: self._ok("{}", code=403); return False
        return True

    def do_GET(self):
        u = urlparse(self.path)
        if u.path == "/":
            if parse_qs(u.query).get("t", [""])[0] != TOKEN: return self._ok("forbidden", "text/plain", 403)
            html = PAGE.replace("__TOKEN__", TOKEN).replace("__PRESET__", json.dumps(PRESET)).replace(
                "__KEY__", json.dumps(load_key())).replace("__OUT__", json.dumps(STATE["out"]))
            return self._ok(html, "text/html; charset=utf-8")
        if not self._guard(): return
        if u.path == "/api/yt/status": return self._ok(json.dumps(yt_status()))
        if u.path == "/api/status": STATE["last_ping"] = time.time(); STATE["pinged"] = True; return self._ok(json.dumps(status()))
        if u.path.startswith("/clips/"):
            name = os.path.basename(unquote(u.path[7:]))
            f = os.path.join(STATE["out"], name)
            if not re.fullmatch(r"clip\d\d\.mp4", name) or not os.path.exists(f): return self._ok("{}", code=404)
            size = os.path.getsize(f); rng = self.headers.get("Range"); start, end = 0, size - 1
            m = re.match(r"bytes=(\d*)-(\d*)", rng or "")
            if m:
                if m.group(1): start = int(m.group(1))
                if m.group(2): end = min(size - 1, int(m.group(2)))
            self.send_response(206 if m else 200)
            self.send_header("Content-Type", "video/mp4"); self.send_header("Accept-Ranges", "bytes")
            self.send_header("Content-Length", str(end - start + 1))
            if m: self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
            if parse_qs(u.query).get("dl"): self.send_header("Content-Disposition", f'attachment; filename="{name}"')
            self.end_headers()
            try:
                with open(f, "rb") as fh:
                    fh.seek(start); left = end - start + 1
                    while left > 0:
                        chunk = fh.read(min(1 << 20, left))
                        if not chunk: break
                        self.wfile.write(chunk); left -= len(chunk)
            except (BrokenPipeError, ConnectionResetError): pass
            return
        self._ok("{}", code=404)

    def do_POST(self):
        if not self._guard(): return
        n = int(self.headers.get("Content-Length") or 0)
        data = json.loads(self.rfile.read(n) or b"{}") if n else {}
        p = urlparse(self.path).path
        if p == "/api/start": return self._ok(json.dumps(start(data)))
        if p == "/api/cancel": return self._ok(json.dumps(cancel()))
        if p == "/api/pick": return self._ok(json.dumps({"path": powershell_pick(data.get("kind", "file"))}))
        if p == "/api/open":
            d = data.get("path") or STATE["out"]
            os.makedirs(d, exist_ok=True); os.startfile(d); return self._ok("{}")
        if p == "/api/yt/client":
            path = powershell_pick("file")
            if path:
                try: yt.set_client(path)
                except Exception as e: return self._ok(json.dumps({"error": str(e)[:200]}))
            return self._ok(json.dumps(yt_status()))
        if p == "/api/yt/connect": yt_connect_bg(); return self._ok("{}")
        if p == "/api/yt/disconnect": yt.disconnect(); return self._ok(json.dumps(yt_status()))
        if p == "/api/yt/upload": return self._ok(json.dumps(yt_upload_bg(data.get("name"), data.get("privacy", "private"))))
        if p == "/api/url":
            u = data.get("url", "")
            if u in ("https://studio.youtube.com", "https://www.tiktok.com/upload", "https://www.instagram.com/", "https://www.facebook.com/reels/create"):
                webbrowser.open(u)
            return self._ok("{}")
        if p == "/api/quit": threading.Thread(target=lambda: (time.sleep(0.3), os._exit(0)), daemon=True).start(); return self._ok("{}")
        self._ok("{}", code=404)


PRESET = ""


def open_window(url):
    for exe in ("msedge", "chrome"):
        path = shutil.which(exe) or {"msedge": r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
                                      "chrome": r"C:\Program Files\Google\Chrome\Application\chrome.exe"}[exe]
        if os.path.exists(path):
            try:
                subprocess.Popen([path, "--app=" + url, "--window-size=1180,800"]); return
            except OSError: pass
    webbrowser.open(url)


def run(preset=""):
    global PRESET
    PRESET = preset
    srv = ThreadingHTTPServer(("127.0.0.1", 0), H)
    url = f"http://127.0.0.1:{srv.server_address[1]}/?t={TOKEN}"
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    open_window(url)
    # close the program when the window is closed (the page pings every 2 s)
    t0 = time.time()
    while True:
        time.sleep(2)
        if not STATE["pinged"] and time.time() - t0 > 90: break
        if STATE["pinged"] and time.time() - STATE["last_ping"] > 25 and not running(): break
    srv.shutdown()


PAGE = r'''<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Shorts Clipper</title>
<style>
:root{--bg:#07080c;--panel:#10131a;--panel2:#161a23;--line:#232836;--text:#f2f4fa;--mute:#8e97aa;--p1:#7c5cff;--p2:#c04bff;--hot:#ff5d73;--ok:#34d399}
*{box-sizing:border-box}html,body{height:100%}
body{margin:0;font:14px/1.45 "Segoe UI",system-ui,sans-serif;background:var(--bg);color:var(--text);
background-image:radial-gradient(800px 420px at 20% -10%,#5b3df530,transparent 70%),radial-gradient(600px 360px at 100% 10%,#c04bff14,transparent 70%);background-attachment:fixed}
.app{max-width:1240px;margin:0 auto;padding:14px 20px 34px}
.top{display:flex;justify-content:space-between;align-items:center;padding:4px 2px 14px}
.logo{font-weight:800;font-size:17px;display:flex;gap:10px;align-items:center}
.logo i{width:30px;height:30px;border-radius:9px;background:linear-gradient(135deg,var(--p1),var(--p2));display:grid;place-items:center;font-style:normal;font-size:15px}
.tag{color:var(--mute);font-size:13px}.pill{font-size:12px;color:var(--mute);border:1px solid var(--line);padding:5px 12px;border-radius:99px}
.layout{display:grid;grid-template-columns:410px minmax(0,1fr);gap:16px;align-items:start}
@media(max-width:920px){.layout{grid-template-columns:1fr}}
.card{background:var(--panel);border:1px solid var(--line);border-radius:16px;padding:16px;box-shadow:0 12px 40px #0006}
.card h2{font-size:12px;text-transform:uppercase;letter-spacing:.9px;color:var(--mute);margin:0 0 10px;font-weight:700}
.sticky{position:sticky;top:14px}
label.l{display:block;font-size:12px;color:var(--mute);margin:0 0 5px}
input[type=text],input[type=password],textarea,select{width:100%;background:#0a0c12;border:1px solid var(--line);color:var(--text);border-radius:10px;padding:10px 12px;font:inherit}
select{padding:9px 10px;cursor:pointer;font-weight:600}select option{background:#10131a}
input:focus,select:focus,textarea:focus{outline:2px solid #7c5cff66;border-color:transparent}
.srcrow{display:flex;gap:8px}.srcrow input{flex:1;min-width:0;padding:13px 13px;font-size:14.5px}
button{font:600 13.5px "Segoe UI",system-ui;border:0;border-radius:10px;padding:10px 14px;cursor:pointer;color:#fff;background:#232836;white-space:nowrap}
button:hover{filter:brightness(1.18)}button:disabled{opacity:.5;cursor:not-allowed}
.go{width:100%;margin-top:14px;background:linear-gradient(135deg,var(--p1),var(--p2));font-size:15.5px;padding:14px;border-radius:12px;box-shadow:0 8px 24px #7c5cff40}
.set{display:grid;grid-template-columns:1fr 1fr;gap:10px 12px;margin-top:14px}
.sw{display:flex;gap:16px;flex-wrap:wrap;margin-top:12px}
.sw label{display:flex;align-items:center;gap:7px;font-size:13px;cursor:pointer;background:#0a0c12;border:1px solid var(--line);border-radius:10px;padding:8px 11px}
.sw input{accent-color:var(--p1);width:15px;height:15px;margin:0}
.folder{display:flex;align-items:center;gap:8px;margin-top:12px;color:var(--mute);font-size:12.5px;border-top:1px solid var(--line);padding-top:12px}
.folder span{overflow:hidden;text-overflow:ellipsis;white-space:nowrap;flex:1;color:var(--text);direction:rtl;text-align:left}
.small{padding:7px 11px;font-size:12px}
details{margin-top:10px;color:var(--mute);font-size:12.5px;border-top:1px solid var(--line);padding-top:10px}details summary{cursor:pointer;font-weight:600;color:var(--text);font-size:13px}
details>*:not(summary){margin-top:8px}
.rowf{display:flex;gap:8px;flex-wrap:wrap;align-items:center}
.steps{display:none}.steps.on{display:block}
.st{display:flex;gap:10px;align-items:center;padding:6px 0;color:var(--mute)}.st b{width:26px;height:26px;border-radius:50%;display:grid;place-items:center;background:var(--panel2);border:1px solid var(--line);font-size:12px;flex:none}
.st.now{color:var(--text)}.st.now b{background:linear-gradient(135deg,var(--p1),var(--p2));border:0;animation:p 1.2s infinite}.st.done b{background:var(--ok);color:#052e1b;border:0}
@keyframes p{50%{box-shadow:0 0 0 6px #7c5cff33}}
.bar{height:7px;background:#1b2030;border-radius:99px;overflow:hidden;margin:10px 0}.bar i{display:block;height:100%;width:0;background:linear-gradient(90deg,var(--p1),var(--p2),var(--hot));transition:width .4s}
.msg{font-size:13px;color:var(--mute)}.msg.err{color:#ff8e8e}.msg.ok{color:var(--ok)}
.log{margin-top:10px;background:#090b10;border:1px solid var(--line);border-radius:10px;padding:9px;font:11.5px/1.5 Consolas,monospace;color:#9aa3b8;max-height:110px;overflow:auto;white-space:pre-wrap}
.empty{text-align:center;padding:34px 18px 26px}
.empty h3{margin:0 0 6px;font-size:20px;letter-spacing:-.3px}.empty p{margin:0 auto 20px;color:var(--mute);max-width:420px}
.how{display:grid;grid-template-columns:repeat(3,1fr);gap:10px;text-align:left}
@media(max-width:1100px){.how{grid-template-columns:1fr}}
.how div{background:#0a0c12;border:1px solid var(--line);border-radius:12px;padding:12px}
.how b{display:inline-grid;place-items:center;width:24px;height:24px;border-radius:50%;background:linear-gradient(135deg,var(--p1),var(--p2));font-size:12px;margin-bottom:6px}
.how span{display:block;font-weight:700;margin-bottom:2px}.how small{color:var(--mute);font-size:12.5px}
.hd{display:flex;justify-content:space-between;align-items:center;margin:0 0 4px}.hd h2{margin:0;font-size:18px;text-transform:none;letter-spacing:0;color:var(--text)}
.grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(210px,1fr));gap:12px;margin-top:12px}
.clip{background:var(--panel2);border:1px solid var(--line);border-radius:14px;overflow:hidden}
.clip video{width:100%;aspect-ratio:9/16;max-height:360px;background:#000;display:block;object-fit:contain}
.clip .m{padding:10px;display:flex;flex-direction:column;gap:8px;font-size:13px}.clip .m>div:first-child{display:flex;justify-content:space-between;color:var(--mute)}
.clip a{background:var(--ok);color:#052e1b;text-decoration:none;font-weight:700;border-radius:9px;padding:9px;text-align:center}
.seo{border-top:1px solid var(--line);padding-top:8px;display:flex;flex-direction:column;gap:5px}.seo small{color:var(--mute);font-size:10.5px;text-transform:uppercase;letter-spacing:.6px}.seo .t{font-weight:700;font-size:13px;line-height:1.3}.seo .tg{color:#9fb0ff;font-size:12px;word-break:break-word}
.ytb{background:#c4302b;color:#fff;padding:6px 9px;font-size:12px;border-radius:8px}.ytb:disabled{opacity:.4}.cp{background:#232836;color:var(--text);padding:6px 9px;font-size:12px;border-radius:8px}.cps{display:flex;gap:6px;flex-wrap:wrap}
.up{display:flex;gap:8px;flex-wrap:wrap;align-items:center;margin-top:8px}.up button{font-size:12.5px;padding:8px 12px}.up span{color:var(--mute);font-size:12.5px}
</style></head><body><div class="app">
<div class="top"><div class="logo"><i>✂</i>Shorts Clipper</div><div class="tag">Long video in. Vertical Shorts out.</div><div class="pill">Free · No watermark</div></div>
<div class="layout">
<div class="card sticky">
 <h2>1 · Add your video</h2>
 <div class="srcrow"><input id="src" type="text" placeholder="Paste a YouTube or Twitch link…"><button id="file">📁 File</button></div>
 <div class="set">
  <div><label class="l">Captions</label><select id="model"><option value="auto" selected>Auto (best)</option><option value="small">Fast (English only)</option><option value="large-v3-turbo">Always accurate</option></select></div>
  <div><label class="l">Language</label><select id="lang"><option value="auto" selected>Auto detect</option><option value="ur">Urdu (اردو)</option><option value="hi">Hindi (हिन्दी)</option><option value="roman">Roman Urdu/Hindi (ABC)</option><option value="en">English</option></select></div>
  <div><label class="l">Clip length</label><select id="len"><option value="15">15 seconds</option><option value="20">20 seconds</option><option value="30" selected>30 seconds</option><option value="45">45 seconds</option><option value="60">60 seconds</option></select></div>
  <div><label class="l">Number of clips</label><select id="max"><option>3</option><option>4</option><option selected>5</option></select></div>
  <div><label class="l">Quality</label><select id="hd"><option value="0" selected>Fast 720p</option><option value="1">HD 1080p</option></select></div>
  <div><label class="l">Style</label><select id="mode"><option value="blur" selected>Fit + blur</option><option value="crop">Center crop</option></select></div>
 </div>
 <div class="sw"><label><input type="checkbox" id="enh" checked> ✨ Enhancer</label><label><input type="checkbox" id="tight"> ✂ Cut silent gaps</label></div>
 <button class="go" id="go">Get clips ✨</button>
 <div class="folder">📂 <span id="out"></span><button class="small" id="chg">Change</button></div>
 <details><summary>YouTube publishing (optional)</summary>
  <div id="ytst">Not connected.</div>
  <div class="rowf"><button class="small" id="ytcl">1. Choose Google client file</button><button class="small" id="ytcon">2. Connect YouTube</button><button class="small" id="ytdis">Disconnect</button></div>
  <div><label class="l">Upload as</label><select id="ytpriv"><option value="private" selected>Private</option><option value="unlisted">Unlisted</option><option value="public">Public</option></select></div>
  <div>You sign in on Google's own page, and a clip is uploaded only when you press its button. Google may keep uploads private until this app passes its review.</div></details>
 <details><summary>Many links at once (optional)</summary>
  <textarea id="links" rows="4" placeholder="One YouTube link per line. Use this instead of the box above, then press Get clips."></textarea>
  <div class="rowf"><div style="flex:1"><label class="l">Posts per day</label><select id="perday"><option>1</option><option>2</option><option selected>3</option><option>4</option><option>5</option></select></div>
  <div class="sw" style="margin:0;flex:2"><label><input type="checkbox" id="autoup"> ⬆ Also upload to my YouTube (private, max 6)</label></div></div>
  <div>Each link gets its own folder, bad links are skipped, and a posting schedule (queue_report.csv) is made. Nothing is posted automatically. Clear this box to go back to one link.</div></details>
 <details><summary>Smarter picking (optional)</summary>
  <div class="sw" style="margin:0"><label><input type="checkbox" id="rank"> Check what is said (slower)</label></div>
  <input id="key" type="password" placeholder="Free Gemini key from aistudio.google.com (optional)"></details>
</div>
<div>
 <div class="card empty" id="empty"><h3>Your clips will show up here</h3><p>Paste a link or choose a video on the left, then press <b>Get clips</b>. You can keep using your PC while it works.</p>
  <div class="how"><div><b>1</b><span>We find the moments</span><small>Shouts, laughs and big reactions are scored.</small></div><div><b>2</b><span>Captions are added</span><small>Urdu, Hindi, Roman or English, word by word.</small></div><div><b>3</b><span>Copy, post, done</span><small>Each clip has a title, description and hashtags.</small></div></div></div>
 <div class="card steps" id="steps">
  <h2>Working on it</h2>
  <div class="st" id="s1"><b>1</b><span>Getting the video audio</span></div>
  <div class="st" id="s2"><b>2</b><span>Finding the best moments</span></div>
  <div class="st" id="s3"><b>3</b><span id="s3t">Making clips with captions</span></div>
  <div class="bar"><i id="bar"></i></div>
  <div class="rowf" style="justify-content:space-between"><div class="msg" id="msg" style="flex:1"></div><button id="cancel">Cancel</button></div>
  <div class="log" id="log"></div>
 </div>
 <div class="card" id="res" style="display:none;margin-top:16px"><div class="hd"><h2 id="rt">Your clips</h2><button id="open">📂 Open folder</button></div>
  <div class="up"><span>Upload helper:</span><button data-u="https://studio.youtube.com">▶ YouTube</button><button data-u="https://www.tiktok.com/upload">♪ TikTok</button><button data-u="https://www.instagram.com/">◎ Instagram</button><button id="csv">📄 Titles file</button></div>
  <div class="grid" id="grid"></div></div>
</div>
</div></div>
<script>
const T="__TOKEN__", $=s=>document.querySelector(s); $("#src").value=__PRESET__; $("#key").value=__KEY__; let OUT=__OUT__; $("#out").textContent=OUT;
const api=(p,b)=>fetch(p+"?t="+T,b?{method:"POST",headers:{"X-Token":T,"Content-Type":"application/json"},body:JSON.stringify(b)}:{headers:{"X-Token":T}}).then(r=>r.json());
$("#file").onclick=async()=>{const r=await api("/api/pick",{kind:"file"}); if(r.path) $("#src").value=r.path};
$("#chg").onclick=async()=>{const r=await api("/api/pick",{kind:"folder"}); if(r.path){OUT=r.path;$("#out").textContent=OUT}};
$("#open").onclick=()=>api("/api/open",{path:OUT});
$("#cancel").onclick=()=>api("/api/cancel",{});
let shown=0, started=false;
$("#go").onclick=async()=>{
  const r=await api("/api/start",{src:$("#src").value,out:OUT,len:+$("#len").value,max:+$("#max").value,lang:$("#lang").value,model:$("#model").value,mode:$("#mode").value,hd:$("#hd").value==="1",enh:$("#enh").checked,tighten:$("#tight").checked,rank:$("#rank").checked,key:$("#key").value,links:$("#links").value,perday:+$("#perday").value,upload:$("#autoup").checked});
  if(r.error){alert(r.error);return}
  started=true;shown=0;$("#grid").innerHTML="";$("#res").style.display="none";$("#steps").classList.add("on");$("#empty").style.display="none";$("#go").disabled=true;$("#cancel").disabled=false;$("#msg").className="msg";$("#msg").textContent="Starting…";
};
const esc=x=>String(x).replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
function seoHtml(c){ if(!c.seo) return ""; const q=v=>esc(v).replace(/\n/g,"&#10;");
  return `<div class="seo"><small>Title</small><div class="t">${esc(c.seo.title)}</div><small>Hashtags</small><div class="tg">${esc(c.seo.hashtags)}</div><div class="cps"><button class="cp" data-v="${q(c.seo.title)}">Copy title</button><button class="cp" data-v="${q(c.seo.description)}">Copy description</button><button class="cp" data-v="${q(c.seo.hashtags)}">Copy tags</button><button class="ytb" data-n="${c.name}" disabled>▶ Upload to YouTube</button></div></div>`}
document.addEventListener("click",e=>{const u=e.target.dataset&&e.target.dataset.u; if(u) api("/api/url",{url:u})});
$("#csv").onclick=()=>api("/api/open",{path:OUT});
let YT={};
$("#ytcl").onclick=async()=>{const r=await api("/api/yt/client",{}); if(r.error)alert(r.error)};
$("#ytcon").onclick=()=>api("/api/yt/connect",{});
$("#ytdis").onclick=()=>api("/api/yt/disconnect",{});
document.addEventListener("click",async e=>{const n=e.target.dataset&&e.target.dataset.n; if(!n||!e.target.classList.contains("ytb"))return;
  if(!confirm("Upload "+n.replace(".mp4","")+" to your YouTube channel as "+$("#ytpriv").value+"?"))return;
  const r=await api("/api/yt/upload",{name:n,privacy:$("#ytpriv").value}); if(r.error)alert(r.error)});
setInterval(async()=>{try{YT=await api("/api/yt/status"); const j=YT.job||{};
  $("#ytst").textContent=(YT.connected?"✅ Connected to YouTube. ":(YT.client?"Client file loaded. Press Connect. ":"Not connected. "))+(j.msg||"")+(j.running&&j.progress?" "+Math.round(j.progress*100)+"%":"");
  document.querySelectorAll(".ytb").forEach(b=>b.disabled=!YT.connected||j.running);
}catch(e){}},2000);
function paint(s){
  const st=s.stage, n=s.total, d=s.done;
  [1,2,3].forEach(i=>{const e=$("#s"+i); e.className="st"+((st>i||s.finished)?" done":(st===i||(i===3&&st>=3))?" now":"")});
  if(st===0&&s.running){$("#s1").className="st now"}
  $("#s3t").textContent=n?`Making clips with captions (${d}/${n})`:"Making clips with captions";
  let p=st<=1?0.05:st===2?0.2:(0.35+0.65*(n?d/n:0)); if(s.finished)p=1;
  if(s.batch){p=s.bt?Math.min(0.97,((s.bn-1)+st*0.25)/s.bt):0.03; if(s.finished)p=1; $("#s3t").textContent=s.bt?`Link ${s.bn} of ${s.bt}`:"Starting…"} $("#bar").style.width=Math.round(p*100)+"%";
  const m=Math.floor(s.elapsed/60)+":"+String(s.elapsed%60).padStart(2,"0");
  if(s.running) $("#msg").textContent="Working… "+m+" elapsed. You can keep using your PC."; else if(s.message){ $("#msg").textContent=s.message; $("#msg").className="msg "+(s.finished?"ok":"err")}
  $("#log").textContent=s.lines.join("\n"); $("#log").scrollTop=1e9;
  $("#go").disabled=s.running; $("#cancel").disabled=!s.running;
  if(s.clips&&s.clips.length>shown){
    $("#res").style.display="block"; const g=$("#grid");
    for(let i=shown;i<s.clips.length;i++){const c=s.clips[i];const div=document.createElement("div");div.className="clip";
      div.innerHTML=`<video controls playsinline preload="metadata" src="/clips/${c.name}?t=${T}"></video><div class="m"><div><b>${c.name.replace(".mp4","").replace("clip","Clip ")}</b><span>${c.mb} MB</span></div><a href="/clips/${c.name}?t=${T}&dl=1" download>⬇ Download</a>${seoHtml(c)}</div>`;g.appendChild(div)}
    g.querySelectorAll(".cp").forEach(b=>{if(!b.onclick)b.onclick=()=>{navigator.clipboard.writeText(b.dataset.v);const o=b.textContent;b.textContent="Copied ✓";setTimeout(()=>b.textContent=o,1200)}});
    shown=s.clips.length; $("#rt").textContent=shown+" clip"+(shown>1?"s":"")+" ready";
  }
}
setInterval(async()=>{try{const s=await api("/api/status"); if(started||s.running){started=true;$("#steps").classList.add("on");$("#empty").style.display="none";paint(s)}}catch(e){}},1500);
window.addEventListener("pagehide",()=>{});
</script></body></html>'''
