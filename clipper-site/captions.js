// In-browser captions: Whisper runs on the user's device (transformers.js). The video is never uploaded.
// Only the speech model files are downloaded (once, then cached by the browser) from jsDelivr / Hugging Face.
const TJS = 'https://cdn.jsdelivr.net/npm/@huggingface/transformers@4.3.2';
const MODEL = 'onnx-community/whisper-base_timestamped';
let asr = null, loading = null;

export async function loadAsr(onStatus) {
  if (asr) return asr;
  if (!loading) loading = (async () => {
    const { pipeline } = await import(TJS);
    const files = {};
    const cb = p => {
      if (p && p.file && p.total) files[p.file] = [p.loaded || 0, p.total];
      const all = Object.values(files); const l = all.reduce((a, b) => a + b[0], 0), t = all.reduce((a, b) => a + b[1], 0);
      if (t && onStatus) onStatus('Downloading speech model (one time)… ' + Math.round(l / t * 100) + '%');
    };
    try {
      if (navigator.gpu) asr = await pipeline('automatic-speech-recognition', MODEL, { device: 'webgpu', dtype: { encoder_model: 'fp32', decoder_model_merged: 'q4' }, progress_callback: cb });
    } catch (e) { console.warn('WebGPU failed, using CPU', e); asr = null; }
    if (!asr) asr = await pipeline('automatic-speech-recognition', MODEL, { device: 'wasm', dtype: 'q8', progress_callback: cb });
  })().catch(e => { loading = null; throw e; });
  await loading; return asr;
}

export async function decode16k(blob) {
  const buf = await blob.arrayBuffer();
  const AC = window.AudioContext || window.webkitAudioContext, ac = new AC();
  const dec = await ac.decodeAudioData(buf); ac.close();
  const off = new OfflineAudioContext(1, Math.ceil(dec.duration * 16000), 16000);
  const src = off.createBufferSource(); src.buffer = dec; src.connect(off.destination); src.start();
  return (await off.startRendering()).getChannelData(0);
}

export async function transcribe(blob, lang, onStatus) {
  const pipe = await loadAsr(onStatus);
  onStatus && onStatus('Reading the clip audio…');
  const audio = await decode16k(blob);
  onStatus && onStatus('Writing captions… (this can take a minute)');
  const opt = { return_timestamps: 'word', chunk_length_s: 30, stride_length_s: 5, task: 'transcribe' };
  if (lang && lang !== 'auto') opt.language = lang;
  const out = await pipe(audio, opt);
  const words = [];
  for (const c of out.chunks || []) {
    const w = (c.text || '').trim(); if (!w) continue;
    const s = c.timestamp[0] ?? 0; let e = c.timestamp[1]; if (e == null || e < s) e = s + 0.4;
    words.push({ w, s, e });
  }
  return words;
}

// groups of up to 3 words, split on long pauses (same idea as the desktop app)
export function groups(words) {
  const out = []; let i = 0;
  while (i < words.length) {
    let g = words.slice(i, i + 3);
    for (let j = 1; j < g.length; j++) if (g[j].s - g[j - 1].e > 0.8) { g = g.slice(0, j); break; }
    i += g.length; out.push({ s: g[0].s, e: Math.max(g[g.length - 1].e, g[0].s + 0.3), words: g });
  }
  return out;
}

export function groupAt(gs, t) { return gs.find(g => t >= g.s && t <= g.e + 0.12) || null; }

const ts = t => { const h = Math.floor(t / 3600), m = Math.floor(t % 3600 / 60), s = Math.floor(t % 60), ms = Math.round((t % 1) * 1000); return [h, m, s].map(x => String(x).padStart(2, '0')).join(':') + ',' + String(ms).padStart(3, '0'); };
export function toSrt(gs) { return gs.map((g, i) => (i + 1) + '\n' + ts(g.s) + ' --> ' + ts(g.e) + '\n' + g.words.map(w => w.w).join(' ') + '\n').join('\n'); }

// draw the active caption group on a canvas (current word in yellow)
export function drawCaption(ctx, W, H, g, t) {
  if (!g) return;
  let size = Math.round(W * 0.07); ctx.textBaseline = 'alphabetic';
  const fit = () => { ctx.font = '800 ' + size + 'px Arial, Helvetica, sans-serif'; };
  fit(); const sp = () => ctx.measureText(' ').width;
  const total = () => g.words.reduce((a, w) => a + ctx.measureText(w.w).width, 0) + sp() * (g.words.length - 1);
  while (total() > W * 0.9 && size > 12) { size -= 2; fit(); }
  const rtl = /[֐-ࣿיִ-﻿]/.test(g.words.map(w => w.w).join(''));   // Urdu / Arabic: first word on the right
  let x = (W - total()) / 2; const y = Math.round(H * 0.78);
  ctx.lineJoin = 'round'; ctx.lineWidth = Math.max(4, size * 0.16); ctx.strokeStyle = '#000';
  for (const w of (rtl ? [...g.words].reverse() : g.words)) {
    const on = t >= w.s - 0.02 && t <= w.e + 0.05;
    ctx.fillStyle = on ? '#ffe600' : '#ffffff';
    ctx.strokeText(w.w, x, y); ctx.fillText(w.w, x, y);
    x += ctx.measureText(w.w).width + sp();
  }
}

// burn captions into a new video by replaying the clip onto a canvas (real time)
export async function burn(videoUrl, gs, onProg) {
  const v = document.createElement('video'); v.src = videoUrl; v.playsInline = true; v.preload = 'auto';
  await new Promise((r, j) => { v.onloadedmetadata = r; v.onerror = () => j(new Error('Could not open the clip.')); });
  const W = v.videoWidth, H = v.videoHeight, cv = document.createElement('canvas'); cv.width = W; cv.height = H;
  const ctx = cv.getContext('2d'), stream = cv.captureStream(30);
  const AC = window.AudioContext || window.webkitAudioContext, ac = new AC(), node = ac.createMediaElementSource(v), dest = ac.createMediaStreamDestination();
  node.connect(dest); dest.stream.getAudioTracks().forEach(tr => stream.addTrack(tr));
  const types = ['video/mp4;codecs=avc1.42E01E,mp4a.40.2', 'video/mp4', 'video/webm;codecs=vp9,opus', 'video/webm;codecs=vp8,opus', 'video/webm'];
  const mime = types.find(t => window.MediaRecorder && MediaRecorder.isTypeSupported(t));
  if (!mime) throw new Error('This browser cannot save video with captions. Use the SRT file, or the Windows app.');
  const rec = new MediaRecorder(stream, { mimeType: mime, videoBitsPerSecond: 6e6 }), chunks = [];
  rec.ondataavailable = e => { if (e.data.size) chunks.push(e.data); };
  const done = new Promise(r => { rec.onstop = r; });
  const draw = () => {
    ctx.drawImage(v, 0, 0, W, H); drawCaption(ctx, W, H, groupAt(gs, v.currentTime), v.currentTime);
    onProg && onProg(v.currentTime / (v.duration || 1));
  };
  const timer = setInterval(draw, 33);   // not requestAnimationFrame: it pauses when the tab is hidden
  v.onended = () => { draw(); setTimeout(() => { clearInterval(timer); rec.stop(); }, 200); };
  await ac.resume(); rec.start(250); await v.play(); draw();
  await done; ac.close();
  return { blob: new Blob(chunks, { type: mime.split(';')[0] }), ext: mime.startsWith('video/mp4') ? 'mp4' : 'webm' };
}
