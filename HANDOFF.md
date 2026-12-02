# Shorts Clipper: handoff notes (2026-11-29)

Owner: Asad (Roman Urdu, not a coder, impatient: keep replies short, simple Roman Urdu, step by step). Goal: free tool that turns long game videos (GTA 6 etc.) into HD 9:16 clips with captions, to attract traffic to his Hostinger Cloud site (AdSense). Accuracy and speed matter most. No paid services/API keys without asking; never ask for passwords/keys in chat.

## Parts
1. `clipper-site/` (+ `clipper-site.zip`): static site, Opus-Clip-style UI. ffmpeg.wasm in the browser (file upload mode only). Link tab opens the Windows app via `clipper://?url=`. `APP_URL` in index.html is empty: put the app download link there.
2. `clipper-app/clipper.py` + `clipper_gui.py`: Python pipeline + tkinter GUI. Link -> audio only -> loudness peaks -> (light language check) -> parallel section downloads -> faster-whisper captions (small default, large-v3-turbo optional, greedy decoding) -> 720p (or `--hd` 1080p) render with light enhancer. Optional `--gemini-key` / `--rank` (UNTESTED with a real key).
3. Windows build: PyInstaller spec at `C:\cb\w\ShortsClipper.spec`, build in `C:\cb` (short path, MAX_PATH). ffmpeg/ffprobe copied into `dist\ShortsClipper\ffmpeg`. Zip: `C:\cb\ShortsClipper-win.zip` (283 MB). CLI self-test: `ShortsClipper.exe --cli <url|file> --out <dir> ...` (log in `%USERPROFILE%\ShortsClipper-cli.log`).

## Measured
- 2 h video, link, 5 clips, 720p: ~14 min on i5-6300U laptop (YouTube section download ~170 KB/s aggregate is the main limit).
- Whisper small greedy ~17 s per 25 s clip; small beam5 was ~95 s; turbo much slower. Urdu fine-tuned whisper-large-v3-urdu-ct2 was WORSE than turbo (hallucinated, 3.5x slower).
- Language check: moments earlier called "cutscene" were actually Hindi commentary (lang hi, 0.95+). Unverified claims about wrong caption language were withdrawn.

## Open items
- User uploads `clipper-site.zip` to a Hostinger subdomain, then check it in Chrome.
- Host the app zip somewhere (GitHub Releases) and set `APP_URL`.
- Gemini ranking untested; AI upscalers (Real-ESRGAN/Video2X) need GPU, skipped; HotClip is AGPL (do not use).
- Kaggle free notebooks (about 30 GPU h/week, 12 h sessions, ~16 GB GPU) were being considered as a free backend: check Kaggle ToS before relying on it; sessions are not meant for always-on serving.
- Unsigned exe -> SmartScreen warning; yt-dlp needs updates over time; AdSense code slots `#ad1/#ad2`.

## Update 2026-11-29 (UI + robustness)
- Desktop app UI is now a local web page in an Edge/Chrome app window (clipper_web.py, server on 127.0.0.1 with token). clipper_gui.py is only the entry (also --cli headless mode used by the UI as a subprocess so Cancel = kill process tree).
- Friendly error messages (private/age-restricted/offline/etc.), Cancel button, progress steps, clip previews + download.
- VC++ runtime DLLs are already bundled in _internal.
- Still open: real-key Gemini test, yt-dlp updater, public app download link, clean-PC test, hosting test of the site.

## Update 2026-11-29 (captions accuracy)
- Tested on Urdu/Hindi clips: Whisper 'small' writes GARBAGE for Urdu (even beam 5) and hallucinated at beam 5; large-v3-turbo greedy (beam 1) ~= turbo beam 5 quality in ~half the time. initial_prompt and repetition_penalty made it worse.
- Default model is now 'auto': small for English, large-v3-turbo for everything else (per-clip language detection). Lang option 'roman' = Whisper Hindi + built-in Devanagari->Roman transliteration (Hinglish/Roman Urdu). Urdu speech is usually detected as 'hi'; choose Urdu explicitly for Urdu script.
- Reference used in tests was turbo beam5 itself (no human ground truth): similarity numbers are a proxy.


## Update 2026-11-29 (SEO)
- Each clip now gets clipNN.txt + clipNN.seo.json + titles.csv (title, description, hashtags), offline heuristics from the clip transcript + video title (+ Gemini if a key is set: untested). UI shows copy buttons and an upload helper (opens YouTube Studio / TikTok / Instagram pages).
- Heuristic titles are okay-ish, not great; Gemini path untested.

## Update 2026-12-01 (moved to Lahore PC)
- Full chat export: chat-export/chat-2026-12-01.zip (transcript .jsonl inside). To continue on another PC: install Claude Code, sign in, clone this repo, tell Claude: "read HANDOFF.md and the chat export, continue from there".
- clipper-app/youtube_upload.py: optional YouTube upload via official Data API (OAuth loopback+PKCE, stdlib only). Tested only against a local MOCK of Google (token + resumable upload flow OK). NOT tested against real Google; not yet wired into the web UI (clipper_web.py) and no privacy-policy page on the site yet.
- Needed from Asad for real test: a Google Cloud project (free) with YouTube Data API v3 + OAuth client type 'Desktop app'; he picks the downloaded client_secret*.json in the app (never send it in chat). Unverified projects upload as private; audit needed for public + quota (10,000 units/day, upload = 1600).
- Next: (1) clean-PC test of the release zip on the Lahore PC, (2) wire YouTube Connect/Upload buttons into clipper_web.py, (3) site privacy.html + deploy site to Hostinger subdomain, (4) yt-dlp update path, (5) public download link.

- 2026-12-01: YouTube Connect/Upload buttons wired into clipper_web.py (tested only against a local mock of Google through the real UI). clipper-site/privacy.html added and linked in the footer (add a contact email in it before submitting to Google).

- 2026-12-01: added tools/setup_dev.ps1, tools/build_windows.ps1 (build script validated on the home laptop: produced a 279 MB zip), requirements.txt, CLAUDE.md for new-PC sessions.

## Update 2026-12-02 (smarter moments + automation)
- clipper.py: link input now mixes loudness with YouTube's "Most replayed" graph (merge_heat) so quiet-but-funny moments can win; clip start/end snap to the nearest pause (snap_bounds). Flags: --no-heat, --no-snap. Tested: unit test on synthetic audio + fake graph; live run on a CC video (Big Buck Bunny): clips matched the replay peaks. NOT tested: a video with real talking/funny content, other channels (small channels often have no replay graph).
- clipper_batch.py (new): `python clipper_batch.py links.txt --out batch [--per-day 3 --times 12:00,16:00,20:00]` -> clips for many links, done.json (failed links retried), queue_report.csv with suggested publish times. Does NOT upload. Tested with local files only (one good, one missing path).
- SEO: `#gaming` only added when the title looks like a game (was hard-coded). Titles are still generic when the clip has no speech.
- Site live at https://clipper.goodmoneysource.com (Hostinger, static, .wasm MIME OK, tested with an 8 s clip). APP_URL still empty (repo is private).
- New exe zip built (v1.1, 285 MB) but NOT run: the build PC blocks unsigned exes (Windows Application Control). Clean-PC test on Lahore PC still pending.
- Hardware seen: build PC = i5-13400F, RTX 3080 10 GB, 32 GB RAM (user said another PC has RTX 3090). Local text-to-video (ComfyUI + LTX-Video / Wan 1.3B) was proposed, not installed. User cannot keep the 3090 PC on all the time.
- Ideas not built yet: VidIQ-like free tools on the site (title score, hashtag/keyword ideas via autocomplete, outlier finder via yt-dlp search), laughter detection, local LLM titles (Ollama), GPU whisper/upscale.
