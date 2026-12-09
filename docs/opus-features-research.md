# Opus-style features: what can be done free (research, 10 Dec 2026)

Checked on GitHub, npm and Hugging Face on 10 Dec 2026. Items marked **(unverified)** were not confirmed from the official page.

## 1. Auto reframe (follow the face, Fill / Split layouts)  -> YES, runs in the browser

| Option | License | Notes |
|---|---|---|
| `@mediapipe/tasks-vision` 1.3.0 (Face Detector, BlazeFace short-range `.tflite`) | Apache-2.0 | npm package, VIDEO mode, runs in the browser. Calls block the UI thread, so use a Web Worker. |
| opencv_zoo YuNet face detector | Apache-2.0 | Small ONNX model. Used by OpenClipper. |
| vladmandic/human | MIT | Active, 3.4k stars. |
| face-api.js | MIT | Not updated since Jan 2024. |

Real projects doing this: **GrepCut/OpenClipper** (MIT, adapts Google AutoFlip + YuNet), **ColinGPT9/clips-studio** (Apache-2.0, YOLOv8 + TalkNet to find the active speaker, Gaming/Reaction webcam layouts),
**Anil-matcha/AI-Youtube-Shorts-Generator** (MIT, 6.7k stars, OpenCV face tracking with motion smoothing), **ClipsAI/clipsai** (MIT, speaker diarization with pyannote).

Plan: sample frames every ~0.4 s, detect faces, pick the main face, smooth the path, build a crop-x curve, apply it with an ffmpeg `crop` expression. Two faces -> split layout (two crops stacked).

## 2. Find moments with a prompt, edit by transcript  -> YES, with limits

- Whisper on Groq (`whisper-large-v3`): free limits reported as 20 requests/min, 2,000/day, **7,200 audio-seconds/hour, 28,800 audio-seconds/day**, 25 MB per file (third-party figures, **unverified**; check console.groq.com). One shared key = about 8 hours of audio per day for all users.
  Ways to scale: users paste their own free Groq key (kept only in their browser), in-browser Whisper (transformers.js, free but slow), or faster-whisper on a KVM/GPU later.
- Picking moments with an LLM is exactly what AI-Youtube-Shorts-Generator (viral score, hook, reason per clip), Clips Studio (LLM scores the transcript) and ClipsAI (TextTiling topic segmentation) do.
- LLM sources: Groq (model names change; two hard-coded names returned 404 on 10 Dec 2026, so list models at run time), Gemini free tier (limits conflict between sources, **unverified**), in-browser WebLLM (Apache-2.0, small models).
- Transcript editing (delete words -> cut the video) only needs word timestamps and ffmpeg. `auto-editor` (Unlicense) shows the silence/cut approach.

## 3. B-roll, voice-over, music, dubbing

- **B-roll**: Pexels API (free, 200 requests/hour, 20,000/month; page says *new key issuance is currently paused*) or Pixabay API (free key, `/api/videos/`, results must be cached 24 h; license text **unverified**). LLM extracts keywords -> search -> overlay a short cutaway.
- **Voice-over (English)**: Kokoro-82M (Apache-2.0, `kokoro-js` 1.2.1, ONNX model Apache-2.0), runs in the browser (WebGPU/WASM). Hindi is listed for the model; Hindi in the browser is **unverified**. No Urdu.
- **Voice-over (Urdu/Hindi)**: `ai4bharat/indic-parler-tts` (Apache-2.0, languages en/hi/ur, large model, needs a GPU server); `ai4bharat/IndicF5` (MIT, Hindi). **Do not use** MMS-TTS Urdu/Hindi (CC-BY-NC, non-commercial: not allowed on an ad-supported site). Edge-TTS (rany2/edge-tts) uses an unofficial Microsoft endpoint (ToS risk). Piper moved to a GPL-3.0 repo.
- **Dubbing**: Whisper -> LLM translate -> TTS -> mix. Clips Studio does 19 languages, with GPU.
- **Music**: ship a few CC0/royalty-free loops on our own server and mix with ffmpeg `sidechaincompress` (auto-duck under speech). Not researched in depth.

## Reference: open-source browser editor
OpenCut (MIT, 100k stars) shows how a full in-browser editor is built.

## Suggested order
1. Caption styles/fonts, hook headline (LLM), logo, progress bar, audio clean.
2. Face-tracking reframe (MediaPipe, in the browser).
3. Moments prompt + transcript editing (Groq Whisper + LLM, with "bring your own key").
4. B-roll (Pixabay/Pexels), English voice-over (Kokoro), music library.
5. Urdu/Hindi voice-over and dubbing (needs GPU: RTX 3080 PC or KVM).
