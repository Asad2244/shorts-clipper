#!/usr/bin/env bash
# Shorts Clipper - free server test. Run on a fresh Ubuntu server. Changes nothing outside ~/cliptest.
# It checks: (1) does YouTube let this server download? (2) how fast is speech-to-text here?
set -u
mkdir -p ~/cliptest && cd ~/cliptest
echo "== 1/4 Installing tools (2-4 minutes) =="
sudo apt-get update -y >/dev/null 2>&1
sudo apt-get install -y ffmpeg python3-venv python3-pip curl >/dev/null 2>&1
python3 -m venv v >/dev/null 2>&1
. v/bin/activate
pip install -q yt-dlp faster-whisper >/dev/null 2>&1
echo "CPU cores: $(nproc)   RAM: $(free -g | awk '/Mem/{print $2}') GB   Arch: $(uname -m)"

echo "== 2/4 YouTube download test =="
URLS=("https://www.youtube.com/watch?v=jNQXAC9IVRw" "https://www.youtube.com/watch?v=UF8uR6Z6KLc")
OK=0
for u in "${URLS[@]}"; do
  rm -f t.* 2>/dev/null
  if yt-dlp -q --no-warnings -f "bv*[height<=720]+ba/b[height<=720]/b" --download-sections "*0-60" -o "t.%(ext)s" "$u" >yt.log 2>&1 && ls t.* >/dev/null 2>&1; then
    echo "YOUTUBE: OK  ($u)"; OK=1; break
  else
    echo "YOUTUBE: BLOCKED/FAILED ($u)"; tail -n 2 yt.log
  fi
done

echo "== 3/4 Speech-to-text speed test =="
if [ "$OK" = "1" ]; then F=$(ls t.* | head -1); else
  echo "(no download, making a 30s test sound instead)"; ffmpeg -loglevel error -f lavfi -i "sine=frequency=300:duration=30" t.wav; F=t.wav; fi
python - <<PY
import time
from faster_whisper import WhisperModel
t=time.time(); m=WhisperModel("base",device="cpu",compute_type="int8"); print("model load: %.1fs"%(time.time()-t))
t=time.time(); seg,info=m.transcribe("$F",word_timestamps=True); n=sum(len(s.words or []) for s in seg)
print("transcribe done: %.1fs, words: %d, language: %s"%(time.time()-t,n,info.language))
PY

echo "== 4/4 RESULT - copy everything from here to Asad =="
echo "YOUTUBE_OK=$OK  CORES=$(nproc)  RAM_GB=$(free -g | awk '/Mem/{print $2}')"
