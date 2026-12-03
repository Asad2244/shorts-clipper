"""Auto Shorts Clipper: link or file -> best moments -> captions -> 9:16 clips.

Usage:
  python clipper.py <url-or-file> [--out clips] [--len 30] [--max 12] [--min-heat 0.55]
                    [--model small] [--lang auto] [--task transcribe|translate]
                    [--mode blur|crop] [--no-captions] [--start SEC --end SEC]
"""
import argparse, os, re, subprocess, sys, json, shutil
import numpy as np

os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "1")
SR = 8000
# no flashing console windows when running as a packaged GUI app on Windows
NOWIN = {"creationflags": 0x08000000} if os.name == "nt" else {}
BASE = os.path.dirname(sys.executable) if getattr(sys, "frozen", False) else os.path.dirname(os.path.abspath(__file__))
for _d in (os.path.join(BASE, "ffmpeg"), BASE):
    if os.path.isdir(_d):
        os.environ["PATH"] = _d + os.pathsep + os.environ.get("PATH", "")


def run(cmd, **kw):
    return subprocess.run(cmd, check=True, **NOWIN, **kw)


def _ffinfo(path):
    """Read file info from ffmpeg's own banner, so we ship only ffmpeg (no ffprobe: saves ~220 MB)."""
    r = subprocess.run(["ffmpeg", "-hide_banner", "-i", path], capture_output=True, **NOWIN)
    return r.stderr.decode("utf-8", "ignore")


def ffprobe_duration(path):
    import re
    m = re.search(r"Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)", _ffinfo(path))
    if not m: raise RuntimeError("Could not read the video length.")
    return int(m.group(1)) * 3600 + int(m.group(2)) * 60 + float(m.group(3))


def audio_pcm(path, start=None, dur=None, sr=SR):
    cmd = ["ffmpeg", "-v", "error"]
    if start is not None: cmd += ["-ss", str(start)]
    cmd += ["-i", path]
    if dur is not None: cmd += ["-t", str(dur)]
    cmd += ["-vn", "-ac", "1", "-ar", str(sr), "-f", "s16le", "-"]
    raw = subprocess.run(cmd, capture_output=True, check=True, **NOWIN).stdout
    return np.frombuffer(raw, dtype=np.int16)


# ---------------- moment detection ----------------
def loud_scores(pcm):
    """Per half-second 'how much louder than its surroundings' score (None if audio is too short)."""
    win = SR // 2
    n = len(pcm) // win
    if n < 4: return None
    x = pcm[: n * win].astype(np.float32).reshape(n, win)
    rms = np.sqrt((x * x).mean(axis=1))
    k = np.ones(4) / 4
    sm = np.convolve(rms, k, mode="same")
    gate = np.sort(sm)[int(n * 0.6)]
    score = np.zeros(n, dtype=np.float32)
    H = 60
    for i in range(n):
        seg = sm[max(0, i - H): min(n, i + H + 1): 2]
        base = np.median(seg)
        if sm[i] >= gate:
            score[i] = sm[i] / (base + 40)
    return score


def merge_heat(moments, heat, pcm, L, n, total):
    """Mix loudness with YouTube's 'Most replayed' graph (what real viewers rewatched).
    Funny / quiet-but-great moments that are not loud still win if viewers replayed them."""
    score = loud_scores(pcm)
    if score is None or not heat: return moments
    best = float(score.max()) or 1.0
    hv = [float(h["value"]) for h in heat]
    hbest = max(hv) or 1.0
    cands = [dict(m) for m in moments]
    for m in cands: m["peak"] = m["start"] + 0.6 * L
    for i in sorted(range(len(heat)), key=lambda k: -hv[k])[:n]:       # extra candidates: top replayed spots
        a0 = int(heat[i]["start_time"] / 0.5)
        a1 = min(len(score), max(a0 + 1, int(heat[i]["end_time"] / 0.5)))
        if a0 >= a1: continue
        peak = (a0 + int(np.argmax(score[a0:a1]))) * 0.5                  # loudest spot inside that replayed stretch
        end = min(total, max(0.0, peak - L * 0.6) + L)
        cands.append({"start": max(0.0, end - L), "end": float(end), "peak": float(peak), "heat": 0.0})
    for m in cands:
        j = min(len(score) - 1, max(0, int(m["peak"] / 0.5)))
        m["loud"] = min(1.0, float(score[j]) / best)
        m["hm"] = heat_at(heat, m["peak"]) / hbest
        m["heat"] = 0.45 * m["loud"] + 0.55 * m["hm"]
    cands.sort(key=lambda m: -m["heat"])
    out = []
    for m in cands:
        if all(abs(m["peak"] - o["peak"]) >= L * 0.8 for o in out): out.append(m)
        if len(out) >= n: break
    top = max(m["heat"] for m in out) or 1.0
    for m in out: m["heat"] = m["heat"] / top
    out.sort(key=lambda m: m["start"])
    return out


def snap_bounds(pcm, m, L, total):
    """Move the clip start/end to the nearest pause so it does not begin or stop in the middle of a sentence."""
    fr = SR // 10
    n = len(pcm) // fr
    if n < 20: return
    x = pcm[: n * fr].astype(np.float32).reshape(n, fr)
    rms = np.convolve(np.sqrt((x * x).mean(axis=1)), np.ones(3) / 3, mode="same")

    def quiet(lo_s, hi_s, ref):
        lo, hi = max(0, int(lo_s * 10)), min(n - 1, int(hi_s * 10))
        if hi <= lo: return ref
        seg = rms[lo:hi + 1]
        ok = np.where(seg <= seg.min() * 1.15 + 1)[0]                    # quietest frames, nearest one to the old cut wins
        return (lo + int(ok[np.argmin(np.abs((lo + ok) / 10.0 - ref))])) / 10.0

    s = quiet(m["start"] - 2.5, m["start"] + 1.0, m["start"])
    e = quiet(m["end"] - 1.0, m["end"] + 2.5, m["end"])
    if L * 0.6 <= e - s <= L + 5 and s < m.get("peak", s + 1) < e:
        m["start"], m["end"] = float(max(0.0, s)), float(min(total, e))


def detect(pcm, L, max_clips, min_heat, total):
    score = loud_scores(pcm)
    if score is None: return []
    order = [i for i in np.argsort(-score) if score[i] > 0]
    if not order: return []
    best = score[order[0]]
    picked, gap = [], L / 0.5
    for i in order:
        if len(picked) >= max_clips: break
        if score[i] / best < min_heat: break
        if all(abs(p - i) >= gap for p in picked): picked.append(i)
    out = []
    for i in picked:
        t = i * 0.5
        end = min(total, max(0, t - L * 0.6) + L)
        start = max(0, end - L)
        out.append({"start": float(start), "end": float(end), "heat": float(score[i] / best)})
    out.sort(key=lambda c: c["start"])
    return out


# ---------------- captions ----------------
def ass_time(t):
    h = int(t // 3600); m = int(t % 3600 // 60); s = t % 60
    return f"{h}:{m:02d}:{s:05.2f}"


def build_ass(words, path, w=720, h=1280):
    """Word-by-word karaoke captions, 3-4 words per line."""
    hdr = f"""[Script Info]
ScriptType: v4.00+
PlayResX: {w}
PlayResY: {h}
WrapStyle: 2

[V4+ Styles]
Format: Name,Fontname,Fontsize,PrimaryColour,SecondaryColour,OutlineColour,BackColour,Bold,Italic,Underline,StrikeOut,ScaleX,ScaleY,Spacing,Angle,BorderStyle,Outline,Shadow,Alignment,MarginL,MarginR,MarginV,Encoding
Style: Cap,Arial,{int(70*w/1080)},&H0000E6FF,&H00FFFFFF,&H00000000,&H64000000,1,0,0,0,100,100,0,0,1,{max(3,int(6*w/1080))},2,2,{int(80*w/1080)},{int(80*w/1080)},{int(420*w/1080)},1

[Events]
Format: Layer,Start,End,Style,Name,MarginL,MarginR,MarginV,Effect,Text
"""
    lines, i = [], 0
    while i < len(words):
        grp = words[i:i + 3]
        # break group early on a long pause
        for j in range(1, len(grp)):
            if grp[j]["s"] - grp[j - 1]["e"] > 0.8:
                grp = grp[:j]; break
        i += len(grp)
        st, en = grp[0]["s"], max(grp[-1]["e"], grp[0]["s"] + 0.3)
        txt = ""
        for k, wd in enumerate(grp):
            nxt = grp[k + 1]["s"] if k + 1 < len(grp) else en
            cs = max(1, int(round((nxt - wd["s"]) * 100)))
            txt += "{\\k%d}%s " % (cs, wd["w"].strip().replace("{", "(").replace("}", ")"))
        lines.append(f"Dialogue: 0,{ass_time(st)},{ass_time(en)},Cap,,0,0,0,,{txt.strip()}")
    with open(path, "w", encoding="utf-8") as f:
        f.write(hdr + "\n".join(lines) + "\n")


HYPE = ["oh my god", "omg", "no way", "what the", "holy", "let's go", "lets go", "yes", "yesss", "wow", "bro", "crazy",
        "insane", "dead", "run", "go go", "get him", "shoot", "watch out", "look out", "help", "no no", "damn", "shit",
        "fuck", "kill", "win", "won", "finally", "unbelievable", "oh no", "yaar", "arre", "kya baat", "maar", "bhaag",
        "ہاں", "واہ", "یار", "ارے", "अरे", "यार", "वाह"]


def text_score(words, dur):
    """0..1: how lively the speech is (talking speed + hype words)."""
    if not words or dur <= 0: return 0.0
    txt = " " + " ".join(w["w"].strip().lower() for w in words) + " "
    rate = min(len(words) / dur / 3.0, 1.0)
    hits = sum(txt.count(k) for k in HYPE)
    return 0.5 * rate + 0.5 * min(hits / 3.0, 1.0)


_INFO = {}
def video_info(url):
    """title / tags / 'most replayed' graph of a link (cached)."""
    if url in _INFO: return _INFO[url]
    try:
        import yt_dlp
        with yt_dlp.YoutubeDL({"quiet": True, "no_warnings": True, "skip_download": True, "noplaylist": True}) as y:
            i = y.extract_info(url, download=False)
        _INFO[url] = {"title": i.get("title") or "", "tags": i.get("tags") or [], "heatmap": i.get("heatmap"), "channel": i.get("channel") or ""}
    except Exception:
        _INFO[url] = {"title": "", "tags": [], "heatmap": None, "channel": ""}
    return _INFO[url]


def youtube_heatmap(url):
    return video_info(url).get("heatmap")


# ---------------- SEO: title / description / hashtags ----------------
_STOP = set("""the a an and or but if so to of in on at for with from by is are was were be been am it its this that these those i you he she we they
me my your our their his her them us do does did done have has had not no yes just like really very can could would should will gonna gonna what when where who why how
all some any more most so than then too out up down over into about back here there now one get got go going know think see look okay ok oh uh um yeah
hai hain ka ki ke mein se ko aur yeh woh ye wo to toh bhi nahi nahin kya hum ham tum main mai ek par pe tha thi the raha rahi rahe kar kiya kuch koi jo abhi ab phir bas yaar bhai
है हैं का की के में से को और यह वो तो भी नहीं क्या हम तुम मैं एक पर पे था थी थे रहा रही रहे कर किया कुछ कोई जो अब फिर बस यार भाई
ہے ہیں کا کی کے میں سے کو اور یہ وہ تو بھی نہیں کیا ہم تم میں ایک پر پے تھا تھی تھے رہا رہی رہے کر کیا کچھ کوئی جو اب پھر بس یار بھائی
मे में मैं ने कि तक लिए लिये इस उस इन उन किसी किसने किसको सकते सकता सकती गया गए गई गयी होगा होगी होंगे हो हूँ हूं थीं वाला वाली वाले ही भी तुम्हारा तुम्हारी मेरा मेरी मेरे हमारा अपना अपने कैसे कहाँ क्यों कब जब तब यहाँ वहाँ""".split())
_STOP |= {__import__("unicodedata").normalize("NFC", w) for w in _STOP}
_GENERIC_TITLE = set("gameplay walkthrough part full game no commentary 4k ps5 pro hd ultra uhd urdu hindi live stream episode ep official trailer new best funny moments video the of and in on a".split())


def _sentences(words):
    sents, cur = [], []
    for i, w in enumerate(words):
        if cur and (w["s"] - cur[-1]["e"] > 0.7): sents.append(cur); cur = []
        cur.append(w)
        if re.search(r"[.!?؟।]$", w["w"].strip()): sents.append(cur); cur = []
    if cur: sents.append(cur)
    return [" ".join(x["w"].strip() for x in s).strip() for s in sents if s]


def _topic_tags(title):
    t = re.sub(r"\b([A-Za-z]{2,5})\s*(\d{1,2})\b", r"\1\2", title or "")
    toks = [x for x in re.findall(r"[A-Za-z0-9\u0900-\u097F\u0600-\u06FF]+", t) if x.lower() not in _GENERIC_TITLE and x.lower() not in _STOP and (len(x) >= 3 or any(c.isdigit() for c in x))]
    out = []
    for x in toks:
        h = "#" + x.lower()
        if h not in out: out.append(h)
    return out[:3]


def make_seo(words, lang, title, url, dur, idx=0):
    """Free, offline title/description/hashtags from the clip's own words. Gemini (optional) can replace it."""
    sents = _sentences(words or [])
    best, bs = "", -1
    for s in sents:
        n = len(s.split()); low = " " + s.lower() + " "
        sc = sum(low.count(k) for k in HYPE) * 2 + (1 if 18 <= len(s) <= 60 else 0) + (1 if 4 <= n <= 10 else 0)
        if sc > bs: best, bs = s, sc
    hook = (best or (sents[0] if sents else "")).strip(" .,-")
    if len(hook) > 60: hook = hook[:60].rsplit(" ", 1)[0]
    topic = re.sub(r"\s+", " ", re.sub(r"[|\-–—].*$", "", title or "")).strip()
    topic = " ".join(w for w in topic.split() if w.lower() not in _GENERIC_TITLE)
    if len(topic) > 40: topic = topic[:40].rsplit(" ", 1)[0]
    # Roman/Urdu/Hindi transcripts are the least reliable text we produce, so when the video has a real title we
    # build the clip title from it (plus the clip number) instead of from the guessed words.
    weak = lang in ("roman", "hi", "ur") and bool(topic)
    if weak: hook = ""
    ttl = (hook + " 🔥") if hook else ((topic + (f" | Best Moment {idx} 🔥" if idx else " best moment 🔥")) if topic else "Best moment 🔥")
    if topic and hook and len(ttl) + len(topic) < 62: ttl = f"{hook} | {topic} 🔥"
    # keywords
    cnt = {}
    for w in ([] if weak else (words or [])):
        for x in re.findall(r"[A-Za-z\u0900-\u097F\u0600-\u06FF]{4,}", w["w"]):
            if x.lower() not in _STOP: cnt[x.lower()] = cnt.get(x.lower(), 0) + 1
    kws = ["#" + k for k, _ in sorted(cnt.items(), key=lambda z: -z[1])[:5]]
    lang_tag = {"hi": "#hindi", "ur": "#urdu", "roman": "#hinglish", "en": "#english"}.get(lang, "")
    tags = []
    is_game = bool(re.search(r"\b(gta|game|games|gaming|gameplay|walkthrough|pubg|minecraft|fortnite|valorant|roblox|ps[45]|xbox|stream|streamer|cod|fifa|cyberpunk|zelda)\b", (title or "").lower()))
    for h in ["#shorts"] + _topic_tags(title) + kws + ([lang_tag] if lang_tag else []) + (["#viral", "#gaming"] if is_game else ["#viral"]):
        if h and h not in tags: tags.append(h)
    tags = tags[:10]
    desc = (hook + ". " if hook else "") + (f"Best moment from {topic}. " if topic else "") + ("Full video: " + url + " " if url and url.startswith("http") else "") + "\n" + " ".join(tags)
    return {"title": ttl[:70], "description": desc.strip(), "hashtags": " ".join(tags)}


def gemini_seo(cands, title, key, lang_hint):
    """Optional: nicer titles with a free Gemini key. cands: [{id, text}] -> {id: {title, description, hashtags}}"""
    import urllib.request
    prompt = ("Write YouTube Shorts / TikTok metadata for each clip. Video: \"%s\". For each clip give a catchy hook title (max 60 chars, "
              "same language and script as the transcript, at most one emoji), a 2 sentence description, and 8 relevant hashtags "
              "(include #shorts). Answer ONLY JSON like [{\"id\":1,\"title\":\"...\",\"description\":\"...\",\"hashtags\":\"#a #b\"}].\n\n" % title
              + "\n".join(f'#{c["id"]}: {c["text"][:400]}' for c in cands))
    body = json.dumps({"contents": [{"parts": [{"text": prompt}]}], "generationConfig": {"responseMimeType": "application/json", "temperature": 0.7}}).encode()
    for model in ("gemini-2.5-flash", "gemini-2.0-flash"):
        try:
            req = urllib.request.Request(f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent",
                                         data=body, headers={"Content-Type": "application/json", "x-goog-api-key": key})
            with urllib.request.urlopen(req, timeout=60) as r:
                txt = json.loads(r.read())["candidates"][0]["content"]["parts"][0]["text"]
            return {int(x["id"]): {"title": str(x["title"])[:80], "description": str(x["description"]), "hashtags": str(x["hashtags"])} for x in json.loads(txt)}
        except Exception as e:
            print(f"      (Gemini SEO {model} failed: {str(e)[:80]})", flush=True)
    return {}


def heat_at(heat, t):
    for h in heat or []:
        if h["start_time"] <= t <= h["end_time"]: return float(h["value"])
    return 0.0


# ---- Devanagari -> Roman (Hinglish / Roman Urdu style) ----
_IV = {"अ": "a", "आ": "a", "इ": "i", "ई": "ee", "उ": "u", "ऊ": "oo", "ऋ": "ri", "ए": "e", "ऐ": "ai", "ओ": "o", "औ": "au", "ऑ": "o"}
_MV = {"ा": "a", "ि": "i", "ी": "ee", "ु": "u", "ू": "oo", "े": "e", "ै": "ai", "ो": "o", "ौ": "au", "ॅ": "e", "ॉ": "o", "ृ": "ri"}
_CN = {"क": "k", "ख": "kh", "ग": "g", "घ": "gh", "ङ": "n", "च": "ch", "छ": "chh", "ज": "j", "झ": "jh", "ञ": "n", "ट": "t", "ठ": "th",
       "ड": "d", "ढ": "dh", "ण": "n", "त": "t", "थ": "th", "द": "d", "ध": "dh", "न": "n", "प": "p", "फ": "f", "ब": "b", "भ": "bh",
       "म": "m", "य": "y", "र": "r", "ल": "l", "व": "v", "श": "sh", "ष": "sh", "स": "s", "ह": "h",
       "क़": "q", "ख़": "kh", "ग़": "gh", "ज़": "z", "ड़": "r", "ढ़": "rh", "फ़": "f"}


_FIX = {"men": "mein", "hamen": "hamein", "tumhen": "tumhein", "yah": "yeh", "vah": "woh", "yoo": "you", "too": "tu", "bahut": "bohot", "aee": "aayi", "kyon": "kyun", "thaink": "thank", "yar": "yaar", "bhaee": "bhai", "ek": "ek"}


def roman(text):
    import unicodedata
    text = unicodedata.normalize("NFC", text)
    out = []
    for word in re.split(r"(\s+)", text):
        if not re.search("[\u0900-\u097F]", word):
            out.append(word); continue
        units = []   # [roman consonant or vowel, has_explicit_vowel, kind]
        i = 0
        while i < len(word):
            ch = word[i]; two = word[i:i + 2]
            if two in _CN: units.append(["C", _CN[two], None]); i += 2; continue
            if ch in _CN:
                base = _CN[ch]
                if i + 1 < len(word) and word[i + 1] == "\u093c": i += 1; base = {"ज": "z", "फ": "f", "क": "q", "ख": "kh", "ग": "gh", "ड": "r", "ढ": "rh"}.get(ch, base)
                units.append(["C", base, None]); i += 1; continue
            if ch in _IV: units.append(["V", _IV[ch], True]); i += 1; continue
            if ch in _MV and units and units[-1][0] == "C": units[-1][2] = _MV[ch]; i += 1; continue
            if ch == "\u094d" and units and units[-1][0] == "C": units[-1][2] = ""; i += 1; continue     # halant
            if ch in "\u0902\u0901": units.append(["N", "n", True]); i += 1; continue                    # anusvara
            if ch == "\u0903": units.append(["N", "h", True]); i += 1; continue
            if ch == "\u093c": i += 1; continue
            units.append(["X", ch, True]); i += 1
        res = []
        for k, (kind, r, v) in enumerate(units):
            if kind != "C": res.append(r); continue
            if v is None:                                   # inherent 'a'
                last = k == len(units) - 1 or all(u[0] == "N" for u in units[k + 1:])
                nxt = units[k + 1] if k + 1 < len(units) else None
                prev_has_vowel = k > 0
                nxt_explicit = nxt is not None and nxt[0] == "C" and nxt[2]
                v = "" if (last or (prev_has_vowel and nxt_explicit)) else "a"
            res.append(r + v)
        w_ = "".join(res)
        if w_.endswith("ee") and len(w_) > 3: w_ = w_[:-2] + "i"          # bhee -> bhi, achchhee -> achchhi
        out.append(_FIX.get(w_, w_))
    s = "".join(out)
    return s.replace("।", ".").replace("॥", ".")


_models = {}
def transcribe_audio(audio, model_name, lang, task, words_on=True):
    """audio: float32 mono 16 kHz numpy array."""
    from faster_whisper import WhisperModel
    if model_name not in _models:
        _models[model_name] = WhisperModel(model_name, device="cpu", compute_type="int8", cpu_threads=os.cpu_count() or 4)
    segs, info = _models[model_name].transcribe(audio, language=None if lang == "auto" else lang, task=task,
                                                vad_filter=True, word_timestamps=words_on, beam_size=1,
                                                condition_on_previous_text=False)
    words = []
    for s in segs:
        for wd in (s.words or []):
            if wd.word.strip():
                words.append({"w": wd.word, "s": wd.start, "e": wd.end})
    return words, info.language


def lang_of(audio):
    """(language, confidence) of a short sample, using the small 'base' model (about 1-2 s)."""
    try:
        from faster_whisper import WhisperModel
        if "base" not in _models:
            _models["base"] = WhisperModel("base", device="cpu", compute_type="int8", cpu_threads=os.cpu_count() or 4)
        res = _models["base"].detect_language(audio[: 16000 * 25])
        return res[0], float(res[1])
    except Exception:
        return None, 0.0


def main_language(pcm16, total_sec, n=12):
    """The video's usual language = what most evenly spread samples say (the streamer talks most of the time)."""
    from collections import Counter
    votes = Counter()
    span = len(pcm16) / 16000
    if span < 60: return None
    for i in range(n):
        s = int((0.05 + 0.9 * i / max(1, n - 1)) * span - 12)
        s = max(0, s) * 16000
        lg, pr = lang_of(pcm16[s: s + 16000 * 25].astype(np.float32) / 32768.0)
        if lg and pr >= 0.5: votes[lg] += pr
    return votes.most_common(1)[0][0] if votes else None


def transcribe(path, model_name, lang, task):
    audio = audio_pcm(path, sr=16000).astype(np.float32) / 32768.0
    return transcribe_audio(audio, model_name, lang, task)


def gemini_scores(cands, key):
    """Optional: ask Gemini (free-tier key supplied by the user) to rate each candidate 0-10.
    Only short transcripts are sent. Returns {id: score} or {} on any problem."""
    import urllib.request
    lines = []
    for c in cands:
        t = " ".join(w["w"].strip() for w in c["words"])[:500] or "(no speech)"
        lines.append(f'#{c["id"]} [{c["start"]:.0f}s-{c["end"]:.0f}s] {t}')
    prompt = ("You pick moments for viral YouTube Shorts from a long gameplay/stream video. Rate each candidate transcript "
              "from 0 to 10 for viral potential. Reward: the streamer's strong reactions, funny or shocking moments, action, "
              "clear hook, self-contained story. Penalize: scripted game cutscene dialogue, menus/loading, silence, rambling. "
              'Answer ONLY with JSON like [{"id":1,"score":7}].\n\n' + "\n".join(lines))
    body = json.dumps({"contents": [{"parts": [{"text": prompt}]}],
                       "generationConfig": {"responseMimeType": "application/json", "temperature": 0.2}}).encode()
    for model in ("gemini-2.5-flash", "gemini-2.0-flash"):
        try:
            req = urllib.request.Request(
                f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent",
                data=body, headers={"Content-Type": "application/json", "x-goog-api-key": key})
            with urllib.request.urlopen(req, timeout=60) as r:
                txt = json.loads(r.read())["candidates"][0]["content"]["parts"][0]["text"]
            return {int(x["id"]): float(x["score"]) for x in json.loads(txt)}
        except Exception as e:
            print(f"      (Gemini {model} failed: {str(e)[:80]})", flush=True)
    return {}


# ---------------- rendering ----------------
ENH = "unsharp=5:5:0.9:3:3:0.4,eq=contrast=1.06:saturation=1.15"  # sharpen + colour (light, keeps rendering fast)


def render(src, ass, out, mode, vw, vh, enhance=True, hd=False):
    """1080x1920 HD output, optional enhancer (denoise/sharpen/colour + loudness)."""
    W, H = (1080, 1920) if hd else (720, 1280)
    cap = f",subtitles={ass}" if ass else ""
    en = ("," + ENH) if enhance else ""
    if mode == "crop":
        cw = int(vh * 9 / 16 // 2 * 2)
        if vw > cw:
            x = int((vw - cw) / 2 // 2 * 2)
            fc = f"[0:v]crop={cw}:{vh}:{x}:0,scale={W}:{H}:flags=lanczos{en},setsar=1{cap}[v]"
        else:
            fc = f"[0:v]scale={W}:{H}:force_original_aspect_ratio=increase:flags=lanczos,crop={W}:{H}{en},setsar=1{cap}[v]"
    else:
        fc = (f"[0:v]split[a][b];[a]scale={W//10}:{H//10}:force_original_aspect_ratio=increase,crop={W//10}:{H//10},"
              f"scale={W}:{H}:flags=bilinear,eq=brightness=-0.08[bg];"
              f"[b]scale={W}:-2:flags=bicubic{en}[fg];[bg][fg]overlay=(W-w)/2:(H-h)/2,setsar=1"
              f"{cap}[v]")
    af = []
    run(["ffmpeg", "-v", "error", "-y", "-i", src, "-filter_complex", fc, "-map", "[v]", "-map", "0:a?",
         "-c:v", "libx264", "-preset", "superfast", "-crf", "21", "-pix_fmt", "yuv420p"] + af +
        ["-c:a", "aac", "-b:a", "128k", "-movflags", "+faststart", out])


def tighten_plan(words, total, min_gap=0.9, pad=0.12):
    """Cut long silent gaps between spoken words. Returns (keep_intervals, new_words) or None
    when nothing is long enough to cut. Each cut leaves ~2*pad seconds so speech still sounds natural."""
    cuts = []
    for p, q in zip(words, words[1:]):
        if q["s"] - p["e"] > min_gap:
            cuts.append((p["e"] + pad, q["s"] - pad))
    if not cuts: return None
    keep, t = [], 0.0
    for a_, b_ in cuts:
        keep.append((t, a_)); t = b_
    keep.append((t, total))
    def shift(x):
        d = 0.0
        for a_, b_ in cuts:
            if x >= b_: d += b_ - a_
            elif x > a_: d += x - a_
        return x - d
    nw = [{"w": w["w"], "s": shift(w["s"]), "e": shift(w["e"])} for w in words]
    return keep, nw


def apply_tighten(seg, keep, out):
    sel = "+".join(f"between(t,{a:.3f},{b:.3f})" for a, b in keep)
    run(["ffmpeg", "-v", "error", "-y", "-i", seg, "-filter_complex",
         f"[0:v]select='{sel}',setpts=N/FRAME_RATE/TB[v];[0:a]aselect='{sel}',asetpts=N/SR/TB[a]",
         "-map", "[v]", "-map", "[a]", "-c:v", "libx264", "-preset", "ultrafast", "-crf", "20", "-c:a", "aac", out])


def video_size(path):
    import re
    info = _ffinfo(path)
    v = next((l for l in info.splitlines() if "Video:" in l), "")
    m = re.search(r",\s*(\d{2,5})x(\d{2,5})[\s,\[]", v)
    if not m: raise RuntimeError("Could not read the video size.")
    return int(m.group(1)), int(m.group(2))


def ytdlp(args):
    import yt_dlp  # called in-process so it also works inside the packaged .exe
    try:
        yt_dlp.main(["--no-warnings", "--no-playlist"] + args)
    except SystemExit as e:
        if e.code not in (0, None):
            raise RuntimeError(f"Download failed (yt-dlp code {e.code}). Check the link or update the app.")


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("input"); ap.add_argument("--out", default="clips")
    ap.add_argument("--len", type=int, default=30); ap.add_argument("--max", type=int, default=5)
    ap.add_argument("--min-heat", type=float, default=0.55)
    ap.add_argument("--model", default="auto", help="auto = small for English, large-v3-turbo for Urdu/Hindi/other (recommended); small; large-v3-turbo"); ap.add_argument("--lang", default="auto")
    ap.add_argument("--task", default="transcribe", choices=["transcribe", "translate"])
    ap.add_argument("--mode", default="blur", choices=["blur", "crop"])
    ap.add_argument("--no-captions", action="store_true")
    ap.add_argument("--no-enhance", action="store_true")
    ap.add_argument("--hd", action="store_true", help="1080x1920 output (slower). Default is fast 720x1280")
    ap.add_argument("--rank", action="store_true", help="smarter picking: check what is said in extra candidates (slower)")
    ap.add_argument("--no-rank", action="store_true", help=argparse.SUPPRESS)
    ap.add_argument("--no-heat", action="store_true", help="do not use YouTube's 'most replayed' graph")
    ap.add_argument("--no-snap", action="store_true", help="do not move clip start/end to the nearest pause")
    ap.add_argument("--tighten", action="store_true", help="cut long silent gaps inside each clip (needs captions on)")
    ap.add_argument("--gemini-key", default=os.environ.get("GEMINI_API_KEY", ""), help="optional free Gemini key for smarter moment ranking")
    ap.add_argument("--start", type=float, default=None); ap.add_argument("--end", type=float, default=None)
    a = ap.parse_args(argv)
    a.out = os.path.abspath(a.out)

    if not re.match(r"https?://", a.input) and not os.path.exists(a.input):
        raise RuntimeError("That file was not found: " + a.input)
    os.makedirs(a.out, exist_ok=True)
    work = os.path.join(a.out, "_work"); os.makedirs(work, exist_ok=True)
    # remove clips left over from earlier runs in this folder, so the results list only shows this run
    import re as _re
    for _f in os.listdir(a.out):
        if _re.fullmatch(r"clip\d\d\.(mp4|txt|seo\.json)", _f) or _f in ("titles.csv", "clips.json"):
            try: os.remove(os.path.join(a.out, _f))
            except OSError: pass
    is_url = re.match(r"https?://", a.input) is not None

    # 1) audio for analysis (audio only: a 2 h video is ~115 MB instead of several GB)
    if is_url:
        print("[1/4] Downloading audio only...", flush=True)
        ap_path = os.path.join(work, "audio.m4a")
        if not os.path.exists(ap_path):
            ytdlp(["-N", "4", "-f", "ba[ext=m4a]/ba", "-o", os.path.join(work, "audio.%(ext)s"), a.input])
            found = [f for f in os.listdir(work) if f.startswith("audio.")]
            ap_path = os.path.join(work, found[0])
        analysis_src = ap_path
    else:
        analysis_src = a.input
    total = ffprobe_duration(analysis_src)
    off = a.start or 0.0
    span = (a.end - off) if a.end else None
    print(f"[2/4] Finding best moments (video {total/60:.1f} min)...", flush=True)
    pcm16 = audio_pcm(analysis_src, start=off if a.start else None, dur=span, sr=16000)   # decoded once, reused below
    n2 = len(pcm16) // 2 * 2
    pcm = ((pcm16[:n2:2].astype(np.int32) + pcm16[1:n2:2]) // 2).astype(np.int16)           # 8 kHz copy for loudness
    rank = (a.rank or bool(a.gemini_key.strip())) and not a.no_rank
    ncand = min(a.max * 2 + 2, 16) if rank else (a.max * 2 if a.max > 1 else 1)
    dur_total = span or total - off
    moments = detect(pcm, a.len, ncand, 0.35 if rank else 0.45, dur_total)
    heat = None
    if is_url and not a.no_heat and not a.start and not a.end:           # most-replayed data lines up only with the whole video
        heat = youtube_heatmap(a.input)
        if heat:
            print("      using YouTube 'most replayed' data", flush=True)
            moments = merge_heat(moments, heat, pcm, a.len, max(ncand, 2), dur_total)
    if not a.no_snap:
        for m in moments: snap_bounds(pcm, m, a.len, dur_total)
    for m in moments: m["start"] += off; m["end"] += off
    print(f"      found {len(moments)} candidate moments", flush=True)
    if not moments:
        print("No clear moments found."); return

    def cut(m, tag):
        seg = os.path.join(work, tag + "_src.mp4")
        if is_url:
            ytdlp(["-N", "4", "-f", ("b[height<=1080]/bv*[height<=1080]+ba" if a.hd else "b[height<=720]/bv*[height<=720]+ba"), "--download-sections", f"*{m['start']:.1f}-{m['end']:.1f}",
                   "--force-keyframes-at-cuts", "--merge-output-format", "mp4", "-o", seg, a.input])
        else:
            run(["ffmpeg", "-v", "error", "-y", "-ss", f"{m['start']:.2f}", "-i", a.input, "-t", f"{m['end']-m['start']:.2f}",
                 "-c:v", "libx264", "-preset", "ultrafast", "-crf", "20", "-c:a", "aac", seg])
        return seg

    main_lang = None
    if not rank and len(moments) > a.max and a.lang == "auto":
        print("      checking languages to skip game cutscenes...", flush=True)
        main_lang = main_language(pcm16, total)
        for m in moments:
            s0 = int((m["start"] - off) * 16000); s1 = int((m["end"] - off) * 16000)
            m["lang"], m["lp"] = lang_of(pcm16[s0:s1].astype(np.float32) / 32768.0)
            m["score"] = m["heat"] * (0.55 if (main_lang and m["lang"] and m["lang"] != main_lang and m["lp"] >= 0.6) else 1.0)
        moments = sorted(moments, key=lambda x: -x["score"])[:a.max]
        moments.sort(key=lambda x: x["start"])
    else:
        moments = moments[:a.max] if not rank else moments

    # 2) re-rank candidates using what is actually said (no video download needed)
    if rank and len(moments) > 1:
        if heat is None and is_url and not a.no_heat: heat = youtube_heatmap(a.input)
        for n, m in enumerate(moments, 1):
            m["id"] = n
            print(f"[3/4] checking moment {n}/{len(moments)} ({m['start']:.0f}s)...", flush=True)
            s0 = int((m["start"] - off) * 16000); s1 = int((m["end"] - off) * 16000)
            m["words"], m["lang"] = [], None
            try:
                m["words"], m["lang"] = transcribe_audio(pcm16[s0:s1].astype(np.float32) / 32768.0, "base", a.lang, a.task, words_on=False)
            except Exception as e:
                print(f"      (speech check skipped: {e})", flush=True)
            m["text"] = text_score(m["words"], m["end"] - m["start"])
            m["hm"] = heat_at(heat, (m["start"] + m["end"]) / 2) if heat else None
        # language consistency: the main voice of the video is usually the streamer. Off-language
        # candidates are mostly game cutscenes / foreign dialogue, so they are pushed down.
        from collections import Counter
        langs = Counter(m["lang"] for m in moments if m["lang"] and m["words"])
        main_lang = langs.most_common(1)[0][0] if langs else None
        for m in moments:
            base = (0.4 * m["heat"] + 0.25 * m["text"] + 0.35 * m["hm"]) if m["hm"] is not None else (0.55 * m["heat"] + 0.45 * m["text"])
            if a.lang == "auto" and main_lang and m["lang"] and m["lang"] != main_lang: base *= 0.6
            if not m["words"]: base *= 0.5
            m["score"] = base
            print(f"      moment {m['id']} @{m['start']:.0f}s: loudness {m['heat']:.2f}, speech {m['text']:.2f}, lang {m['lang']}, score {base:.2f}", flush=True)
        if a.gemini_key:
            print("      asking Gemini to rate moments...", flush=True)
            gs = gemini_scores(moments, a.gemini_key.strip())
            if gs:
                for m in moments:
                    if m["id"] in gs: m["score"] = 0.4 * m["score"] + 0.6 * (gs[m["id"]] / 10.0)
        moments = sorted(moments, key=lambda x: -x["score"])[:a.max]
        moments.sort(key=lambda x: x["start"])

    # download all chosen clips at the same time, and work on each one as soon as it arrives
    from concurrent.futures import ThreadPoolExecutor
    tags = [f"clip{n:02d}" for n in range(1, len(moments) + 1)]
    print(f"[3/4] Downloading {len(moments)} clips...", flush=True)
    results = []
    vinfo = video_info(a.input) if is_url else {"title": os.path.splitext(os.path.basename(a.input))[0], "tags": [], "heatmap": None}
    seos = {}
    with ThreadPoolExecutor(max_workers=min(5, len(moments)) if is_url else 2) as ex:
        futs = [ex.submit(cut, m, tg) for m, tg in zip(moments, tags)]
        for n, (m, fut) in enumerate(zip(moments, futs), 1):
            tag = tags[n - 1]
            try:
                seg = fut.result()
            except Exception as e:          # one bad download must not throw away the clips that worked
                print(f"      {tag} skipped (download failed): {str(e)[:120]}", flush=True)
                continue
            print(f"[3/4] {tag}: {m['start']:.0f}s-{m['end']:.0f}s (score {m.get('score', m['heat']):.2f})", flush=True)
            ass_name, lang = None, None
            if not a.no_captions:
                cl = a.lang
                if cl == "roman":
                    pass
                elif cl == "auto":
                    if m.get("lang") is not None and m.get("lp", 0) >= 0.75:
                        cl = m["lang"]
                    else:
                        lg, pr = lang_of(audio_pcm(seg, sr=16000).astype(np.float32) / 32768.0)
                        cl = lg if (lg and pr >= 0.6) else (main_lang or "en")
                    # Whisper calls spoken Urdu "Hindi" too. Roman letters are readable by both audiences,
                    # so in Auto mode we write Roman; pick "Hindi" or "Urdu" yourself for that script.
                    if cl == "hi": cl = "roman"
                # English: the fast model is fine. Urdu/Hindi/others need the accurate model
                # (tested: 'small' writes garbage for Urdu, 'large-v3-turbo' is accurate).
                mdl = a.model if a.model != "auto" else ("small" if cl == "en" else "large-v3-turbo")
                if cl == "roman" and a.model == "small": mdl = "large-v3-turbo"
                if mdl == "small" and cl in ("ur", "hi", "pa", "bn", "ar", "fa"):
                    print("      note: Fast captions are not accurate for this language. Use Accurate/Auto.", flush=True)
                print(f"      captions: language {cl}, model {mdl}" + (" (first time downloads ~1.6 GB)" if mdl.startswith("large") and "large-v3-turbo" not in _models else "") + "...", flush=True)
                words, lang = transcribe(seg, mdl, "hi" if cl == "roman" else cl, a.task)
                if cl == "roman":
                    for w_ in words: w_["w"] = roman(w_["w"])
                if words and a.tighten:
                    tp = tighten_plan(words, ffprobe_duration(seg))
                    if tp:
                        tseg = os.path.join(work, tag + "_tight.mp4")
                        try:
                            apply_tighten(seg, tp[0], tseg)
                            seg, words = tseg, tp[1]
                            print(f"      removed dead air: {len(tp[0]) - 1} gap(s) cut", flush=True)
                        except Exception as e:
                            print(f"      (dead-air cut skipped: {e})", flush=True)
                if words:
                    ass_name = tag + ".ass"
                    build_ass(words, os.path.join(work, ass_name), *((1080, 1920) if a.hd else (720, 1280)))
            seo = make_seo(words if not a.no_captions else [], cl if not a.no_captions else "", vinfo.get("title"), a.input if is_url else "", m["end"] - m["start"], n)
            seos[n] = {"seo": seo, "text": " ".join(x["w"].strip() for x in (words if not a.no_captions else []))}
            with open(os.path.join(a.out, tag + ".seo.json"), "w", encoding="utf-8") as fh: json.dump(seo, fh, ensure_ascii=False)
            vw, vh = video_size(seg)
            out = os.path.abspath(os.path.join(a.out, tag + ".mp4"))
            cwd = os.getcwd(); os.chdir(work)
            try: render(os.path.basename(seg), ass_name, out, a.mode, vw, vh, enhance=not a.no_enhance, hd=a.hd)
            finally: os.chdir(cwd)
            results.append({"clip": out, "start": m["start"], "end": m["end"], "score": m.get("score"), "lang": lang})
            print(f"      done -> {out}", flush=True)
    if a.gemini_key.strip() and seos:
        print("      writing nicer titles with Gemini...", flush=True)
        gs = gemini_seo([{"id": n, "text": v["text"]} for n, v in seos.items() if v["text"]], vinfo.get("title"), a.gemini_key.strip(), a.lang)
        for n, g in gs.items():
            if n in seos:
                seos[n]["seo"] = g
                with open(os.path.join(a.out, f"clip{n:02d}.seo.json"), "w", encoding="utf-8") as fh: json.dump(g, fh, ensure_ascii=False)
    if not results:
        raise RuntimeError("No clip could be downloaded. Check the link, or update the app (YouTube changes often).")
    import csv
    with open(os.path.join(a.out, "titles.csv"), "w", encoding="utf-8-sig", newline="") as fh:
        wr = csv.writer(fh); wr.writerow(["clip", "title", "description", "hashtags"])
        for n, v in sorted(seos.items()):
            wr.writerow([f"clip{n:02d}.mp4", v["seo"]["title"], v["seo"]["description"], v["seo"]["hashtags"]])
            with open(os.path.join(a.out, f"clip{n:02d}.txt"), "w", encoding="utf-8") as tf:
                tf.write(v["seo"]["title"] + "\n\n" + v["seo"]["description"] + "\n")
    with open(os.path.join(a.out, "clips.json"), "w", encoding="utf-8") as f:
        json.dump(results, f, ensure_ascii=False, indent=1)
    print(f"[4/4] All done: {len(results)} clips in {a.out}", flush=True)


if __name__ == "__main__":
    main()
