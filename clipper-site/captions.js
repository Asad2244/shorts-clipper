// In-browser captions: Whisper runs on the user's device (transformers.js). The video is never uploaded.
// Only the speech model files are downloaded (once, then cached by the browser) from jsDelivr / Hugging Face.
const TJS = 'https://cdn.jsdelivr.net/npm/@huggingface/transformers@4.3.2';
// English: small fast model. Urdu / Hindi: bigger model, much better words (one-time ~240 MB download, then cached).
const MODELS = { base: 'onnx-community/whisper-base_timestamped', small: 'onnx-community/whisper-small_timestamped' };
const pipes = {}, loading = {};

export async function loadAsr(onStatus, size = 'base') {
  if (pipes[size]) return pipes[size];
  if (!loading[size]) loading[size] = (async () => {
    const { pipeline } = await import(TJS);
    const files = {};
    const cb = p => {
      if (p && p.file && p.total) files[p.file] = [p.loaded || 0, p.total];
      const all = Object.values(files); const l = all.reduce((a, b) => a + b[0], 0), t = all.reduce((a, b) => a + b[1], 0);
      if (t && onStatus) onStatus('Downloading speech model (one time, ' + Math.round(t / 1048576) + ' MB)… ' + Math.round(l / t * 100) + '%');
    };
    let asr = null;
    try {
      const ad = navigator.gpu && await navigator.gpu.requestAdapter(), f16 = !!(ad && ad.features.has('shader-f16'));
      const enc = size === 'base' ? 'fp32' : (f16 ? 'fp16' : 'fp32');
      if (ad) asr = await pipeline('automatic-speech-recognition', MODELS[size], { device: 'webgpu', dtype: { encoder_model: enc, decoder_model_merged: 'q4' }, progress_callback: cb });
    } catch (e) { console.warn('WebGPU failed, using CPU', e); asr = null; }
    if (!asr) asr = await pipeline('automatic-speech-recognition', MODELS[size], { device: 'wasm', dtype: 'q8', progress_callback: cb });
    pipes[size] = asr;
  })().catch(e => { loading[size] = null; throw e; });
  await loading[size]; return pipes[size];
}

export async function decode16k(blob) {
  const buf = await blob.arrayBuffer();
  const AC = window.AudioContext || window.webkitAudioContext, ac = new AC();
  const dec = await ac.decodeAudioData(buf); ac.close();
  const off = new OfflineAudioContext(1, Math.ceil(dec.duration * 16000), 16000);
  const src = off.createBufferSource(); src.buffer = dec; src.connect(off.destination); src.start();
  return (await off.startRendering()).getChannelData(0);
}

// HD captions: the site's own server forwards the clip audio to Whisper large-v3 (much better Urdu/Hindi).
// If it is not set up, busy, or fails, we quietly use the in-browser model instead.
let cloudOk = null;
export async function cloudReady() {
  if (cloudOk !== null) return cloudOk;
  try { const r = await fetch('api/stt.php?ready=1', { cache: 'no-store' }); cloudOk = r.ok && (await r.json()).ok === true; }
  catch (_) { cloudOk = false; }
  return cloudOk;
}
async function cloudWords(blob, lang) {
  const fd = new FormData(); fd.append('audio', blob, blob.type === 'audio/wav' ? 'clip.wav' : 'clip.m4a'); fd.append('lang', lang || 'auto');
  const ac = new AbortController(), tm = setTimeout(() => ac.abort(), 30000);
  try {
    const r = await fetch('api/stt.php', { method: 'POST', body: fd, signal: ac.signal });
    if (!r.ok) return null;
    const j = await r.json(); return Array.isArray(j.words) ? j.words : null;
  } catch (_) { return null; } finally { clearTimeout(tm); }
}

// Whisper word times come out a little LATE (about 0.1 s after the real voice). Showing words a bit early feels in sync.
const CAP_LEAD = 0.15;
const lead = ws => ws.map(w => { const s = Math.max(0, w.s - CAP_LEAD), e = Math.max(s + 0.15, w.e - CAP_LEAD); return { w: w.w, s, e }; });

export async function transcribe(blob, lang, onStatus) {
  if (await cloudReady()) {
    onStatus && onStatus('writing HD captions…');
    const w = await cloudWords(blob, lang);
    if (w && w.length) return lead(w);
  }
  const pipe = await loadAsr(onStatus, 'base');   // 'small' = better Urdu but ~390 MB and ~20x slower: kept for a later server/app version
  onStatus && onStatus('Reading the clip audio…');
  const audio = await decode16k(blob);
  onStatus && onStatus('Writing captions… (this can take a minute)');
  const opt = { return_timestamps: 'word', chunk_length_s: 30, stride_length_s: 5, task: 'transcribe' };
  if (lang && lang !== 'auto') opt.language = lang === 'roman' ? 'urdu' : lang;
  const out = await pipe(audio, opt);
  const words = [];
  for (const c of out.chunks || []) {
    const w = (c.text || '').trim(); if (!w) continue;
    const s = c.timestamp[0] ?? 0; let e = c.timestamp[1]; if (e == null || e < s) e = s + 0.4;
    words.push({ w, s, e });
  }
  return lead(words);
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

// caption looks. The user picks one before making clips (look + where it sits).
export const CAP_STYLES = {
  classic: { name: 'Classic', font: 'Arial, Helvetica, sans-serif', size: 0.07, on: '#ffe600', off: '#ffffff', stroke: 0.16, upper: false, box: false },
  bold:    { name: 'Bold',    font: 'Impact, "Arial Black", Arial, sans-serif', size: 0.088, on: '#ffe600', off: '#ffffff', stroke: 0.2, upper: true, box: false },
  box:     { name: 'Box',     font: 'Arial, Helvetica, sans-serif', size: 0.062, on: '#c6f432', off: '#ffffff', stroke: 0, upper: false, box: true },
  clean:   { name: 'Clean',   font: 'Arial, Helvetica, sans-serif', size: 0.06, on: '#7ee0a1', off: '#ffffff', stroke: 0.06, upper: false, box: false, shadow: true },
};
export const CAP_POS = { bottom: 0.78, middle: 0.52, top: 0.2 };
let ST = CAP_STYLES.classic, POS = CAP_POS.bottom;
export const CAP_HL = { auto: null, yellow: '#ffe600', green: '#7dff4f', pink: '#ff5fa8', cyan: '#3de8ff', orange: '#ff9d2e' };
export const CAP_SIZE = { small: 0.85, medium: 1, large: 1.2 };
export function setCapStyle(style, pos, hl, size) {
  const b = CAP_STYLES[style] || CAP_STYLES.classic;
  ST = { ...b, on: CAP_HL[hl] || b.on, size: b.size * (CAP_SIZE[size] || 1) };
  POS = CAP_POS[pos] || CAP_POS.bottom;
}

export function peekStyle() { return [ST, POS]; }
export function restoreStyle(st, pos) { ST = st; POS = pos; }

// draw the active caption group on a canvas (current word highlighted)
export function drawCaption(ctx, W, H, g, t) {
  if (!g) return;
  const rtl = /[֐-ࣿיִ-﻿]/.test(g.words.map(w => w.w).join(''));   // Urdu / Arabic: first word on the right
  const T = w => (ST.upper && !rtl ? w.w.toUpperCase() : w.w);
  // Urdu letters look much smaller than Latin at the same size, so they get a bigger size and a heavier outline
  let size = Math.round(W * ST.size * (rtl ? 1.55 : 1)); ctx.textBaseline = 'alphabetic';
  const fit = () => { ctx.font = '800 ' + size + 'px ' + ST.font; };
  fit(); const sp = () => ctx.measureText(' ').width;
  const total = () => g.words.reduce((a, w) => a + ctx.measureText(T(w)).width, 0) + sp() * (g.words.length - 1);
  while (total() > W * (ST.box ? 0.82 : 0.9) && size > 12) { size -= 2; fit(); }
  let x = (W - total()) / 2; const y = Math.round(H * POS);
  if (ST.box) {
    const pad = size * 0.45, bx = x - pad, by = y - size * 0.92, bw = total() + pad * 2, bh = size * 1.4, r = size * 0.3;
    ctx.fillStyle = 'rgba(0,0,0,0.74)'; ctx.beginPath();
    ctx.moveTo(bx + r, by); ctx.arcTo(bx + bw, by, bx + bw, by + bh, r); ctx.arcTo(bx + bw, by + bh, bx, by + bh, r);
    ctx.arcTo(bx, by + bh, bx, by, r); ctx.arcTo(bx, by, bx + bw, by, r); ctx.closePath(); ctx.fill();
  }
  ctx.lineJoin = 'round'; ctx.lineWidth = Math.max(2, size * (rtl && !ST.box ? Math.max(ST.stroke, 0.2) : ST.stroke)); ctx.strokeStyle = '#000';
  if (ST.shadow) { ctx.shadowColor = 'rgba(0,0,0,0.85)'; ctx.shadowBlur = size * 0.25; ctx.shadowOffsetY = size * 0.05; }
  for (const w of (rtl ? [...g.words].reverse() : g.words)) {
    const on = t >= w.s - 0.02 && t <= w.e + 0.05;
    ctx.fillStyle = on ? ST.on : ST.off;
    if (ST.stroke) ctx.strokeText(T(w), x, y);
    ctx.fillText(T(w), x, y);
    x += ctx.measureText(T(w)).width + sp();
  }
  ctx.shadowColor = 'transparent'; ctx.shadowBlur = 0; ctx.shadowOffsetY = 0;
}

// caption track for ffmpeg: one transparent PNG strip per caption state + an ffconcat timeline.
// ffmpeg lays it over the clip in the same pass that makes the clip, so the video stays smooth.
export async function capTrack(gs, W, H) {
  const bh = Math.round(H * 0.2 / 2) * 2, y0 = Math.max(0, Math.min(H - bh, Math.round((H * POS - bh * 0.62) / 2) * 2));
  const cv = document.createElement('canvas'); cv.width = W; cv.height = bh; const ctx = cv.getContext('2d');
  const png = async () => new Uint8Array(await (await new Promise(r => cv.toBlob(r, 'image/png'))).arrayBuffer());
  const files = [{ name: 'cap_b.png', data: await png() }];   // blank
  const lines = ['ffconcat version 1.0']; let cur = 0, n = 0, last = 'cap_b.png';
  const add = (f, d) => { if (d <= 0.005) return; lines.push(`file '${f}'`, 'duration ' + d.toFixed(3)); last = f; };
  for (let k = 0; k < gs.length; k++) {
    const g = gs[k], next = gs[k + 1];
    const s = Math.max(g.s, cur), e = Math.min(Math.max(g.e + 0.12, s + 0.3), next ? next.s : Infinity);
    if (e <= s) continue;
    add('cap_b.png', s - cur);
    const pts = [s, ...g.words.map(w => w.s).filter(t => t > s + 0.05 && t < e - 0.05), e];
    for (let j = 0; j < pts.length - 1; j++) {
      ctx.clearRect(0, 0, W, bh); ctx.save(); ctx.translate(0, -y0);
      drawCaption(ctx, W, H, g, (pts[j] + pts[j + 1]) / 2); ctx.restore();
      const name = 'cap_' + (n++) + '.png'; files.push({ name, data: await png() });
      add(name, pts[j + 1] - pts[j]);
    }
    cur = e;
  }
  add('cap_b.png', 1); lines.push(`file '${last}'`);
  return { files, list: lines.join('\n') + '\n', y: y0 };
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
