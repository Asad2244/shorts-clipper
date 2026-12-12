<?php
/*
 * Shorts Clipper: speech-to-text bridge.
 * The browser sends only the short audio of one clip; this file forwards it to Groq (Whisper large-v3)
 * and returns word timings. The Groq API key stays on the server and is never sent to the browser.
 *
 * Key: put it in a file named groq_key.txt one folder ABOVE public_html (not reachable from the web),
 * or set the environment variable GROQ_API_KEY.
 * If there is no key, the limit is reached, or Groq fails, this returns an error and the website
 * falls back to the small in-browser model, so users are never blocked.
 */
header('Content-Type: application/json; charset=utf-8');
header('Cache-Control: no-store');
header('X-Content-Type-Options: nosniff');

$ALLOWED = ['clipper.goodmoneysource.com', 'apksmok.com', 'www.apksmok.com'];
$MAX_BYTES = 6 * 1024 * 1024;       // one clip's audio is far smaller than this
$PER_HOUR = 60;                     // requests per visitor IP per hour

function out($code, $data) { http_response_code($code); echo json_encode($data, JSON_UNESCAPED_UNICODE); exit; }


// Whisper sometimes mishears names and English words inside Urdu speech (for example "kitchen" heard as "cushion").
// A free Groq language model reads the whole sentence and fixes only the clearly wrong words
// (same number of words, same order). For Roman Urdu it also writes each word in Latin letters.
// If it fails, the original words are used and the reason is kept in $ROM_DBG.
$ROM_DBG = ''; $ROM_FAILED = 0; $DEAD_MODELS = [];
$SYS_ROMAN = 'You turn speech-recognition output into clean Roman Urdu captions. The input is a JSON array of words from a spoken Urdu transcript (Urdu script; English words may appear in Urdu script or be misspelled). A machine recognised the speech, so some words are wrong. Step 1: using the whole sentence as context, replace a word ONLY when it is clearly a mistake or makes no sense, with the word that was most likely said (for example an English word like kitchen that was written as cushion). Step 2: write every word in Roman Urdu (Latin letters) the way people type it in chat: main, hai, kya, nahi, aap, zindagi, shukriya. English words stay in normal English spelling. Reply with JSON only: {"words":[...]} with EXACTLY the same number of items in the same order, one word for each input word, no punctuation.';
$SYS_URDU = 'You fix speech-recognition mistakes in an Urdu transcript. The input is a JSON array of words in Urdu script. Using the whole sentence as context, replace a word ONLY when it is clearly wrong or makes no sense, with the word that was most likely said (this includes English words spoken inside Urdu that were misheard, for example the Urdu-script word for cushion when the story is about a kitchen with a stove: the speaker said kitchen, so write it as کچن). Also correct every spelling mistake to standard Urdu spelling (for example مصبت must be مثبت, گلتی must be غلطی, دشمنہ must be دشمن). Do not rewrite, reorder, add or remove anything else. Keep Urdu script (English loanwords stay in Urdu script). Reply with JSON only: {"words":[...]} with EXACTLY the same number of items in the same order.';
// Groq renames and retires models, so ask Groq which chat models exist (cached for 6 hours) instead of hard-coding names.
function chatModels($key) {
  $f = sys_get_temp_dir() . '/sc_chat_models_v2.json';
  if (is_file($f) && time() - filemtime($f) < 21600) { $c = json_decode(file_get_contents($f), true); if (is_array($c) && count($c)) return $c; }
  $ch = curl_init('https://api.groq.com/openai/v1/models');
  curl_setopt_array($ch, [CURLOPT_HTTPHEADER => ['Authorization: Bearer ' . $key], CURLOPT_RETURNTRANSFER => true, CURLOPT_CONNECTTIMEOUT => 6, CURLOPT_TIMEOUT => 12]);
  $res = curl_exec($ch); $code = (int)curl_getinfo($ch, CURLINFO_HTTP_CODE); curl_close($ch);
  $ids = [];
  if ($res !== false && $code === 200) { $j = json_decode($res, true); foreach (($j['data'] ?? []) as $m) { if (!empty($m['id'])) $ids[] = $m['id']; } }
  $skip = ['whisper', 'guard', 'tts', 'playai', 'orpheus', 'safeguard', 'embed', 'compound'];
  $pref = ['gpt-oss-120b', 'llama-3.3-70b', 'llama-4', 'qwen', 'kimi', 'gpt-oss-20b', 'llama-3.1-8b', 'llama', 'gemma', 'mixtral'];
  $out = [];
  foreach ($pref as $p) {
    foreach ($ids as $id) {
      $bad = false; foreach ($skip as $sk) { if (stripos($id, $sk) !== false) { $bad = true; break; } }
      if (!$bad && stripos($id, $p) !== false && !in_array($id, $out)) $out[] = $id;
    }
  }
  if (count($out)) @file_put_contents($f, json_encode($out));
  return $out;
}

// One model call for one small list. Tries a few free models; returns null if all fail.
function llmChunk($key, $list, $sys) {
  global $ROM_DBG;
  global $DEAD_MODELS;
  $tried = 0;
  foreach (chatModels($key) as $model) {
    if (!empty($DEAD_MODELS[$model])) continue;
    if (++$tried > 4) break;
    $payload = ['model' => $model, 'temperature' => 0, 'response_format' => ['type' => 'json_object'],
      'messages' => [['role' => 'system', 'content' => $sys], ['role' => 'user', 'content' => json_encode(['words' => $list], JSON_UNESCAPED_UNICODE)]]];
    if (stripos($model, 'gpt-oss') !== false) $payload['reasoning_effort'] = 'low';
    $ch = curl_init('https://api.groq.com/openai/v1/chat/completions');
    curl_setopt_array($ch, [CURLOPT_POST => true, CURLOPT_POSTFIELDS => json_encode($payload, JSON_UNESCAPED_UNICODE), CURLOPT_HTTPHEADER => ['Authorization: Bearer ' . $key, 'Content-Type: application/json'], CURLOPT_RETURNTRANSFER => true, CURLOPT_CONNECTTIMEOUT => 8, CURLOPT_TIMEOUT => 25]);
    $res = curl_exec($ch); $code = (int)curl_getinfo($ch, CURLINFO_HTTP_CODE); curl_close($ch);
    if ($res === false || $code !== 200) { if ($code === 404) $DEAD_MODELS[$model] = true; $ROM_DBG .= $model . ':' . $code . ' | '; continue; }
    $j = json_decode($res, true);
    $o = json_decode($j['choices'][0]['message']['content'] ?? '', true);
    $out = $o['words'] ?? null;
    if (!is_array($out) || count($out) !== count($list)) { $ROM_DBG .= $model . ':count ' . (is_array($out) ? count($out) : 'none') . '/' . count($list) . ' | '; continue; }
    $clean = [];
    foreach ($out as $k => $r) { $r = trim(preg_replace("/[^\p{L}\p{M}\p{N}\x27\x{200C}\x{200D}\-]/u", "", (string)$r)); $clean[] = $r !== '' ? $r : $list[$k]; }
    return $clean;
  }
  return null;
}
// Splits long lists into small pieces. If a piece fails, it is split in half and tried again.
function llmPiece($key, $list, $sys) {
  $r = llmChunk($key, $list, $sys);
  if ($r !== null) return $r;
  $n = count($list);
  if ($n <= 4) return null;
  $h = intdiv($n, 2);
  $a = llmPiece($key, array_slice($list, 0, $h), $sys);
  $b = llmPiece($key, array_slice($list, $h), $sys);
  if ($a === null || $b === null) return null;
  return array_merge($a, $b);
}
function llmWords($key, $list, $sys) {
  global $ROM_FAILED;
  $out = [];
  foreach (array_chunk($list, 40) as $piece) {
    $r = llmPiece($key, $piece, $sys);
    if ($r === null) { $ROM_FAILED++; $r = $piece; }   // keep the original words of a piece that could not be converted
    $out = array_merge($out, $r);
  }
  return $out;
}

function groq_key() {
  $k = getenv('GROQ_API_KEY');
  if (!$k) { $f = dirname(__DIR__, 2) . '/groq_key.txt'; if (is_readable($f)) $k = trim(file_get_contents($f)); }
  return $k ?: '';
}

// Gemini writes much better Urdu than Whisper on fast or noisy speech, but its word times are not reliable.
// So: words from Gemini, times from Whisper. Optional: without gemini_key.txt (next to groq_key.txt) nothing changes.
function gemini_key() {
  $k = getenv('GEMINI_API_KEY');
  if (!$k) { $f = dirname(__DIR__, 2) . '/gemini_key.txt'; if (is_readable($f)) $k = trim(str_replace("\xEF\xBB\xBF", '', file_get_contents($f))); }
  return $k ?: '';
}
function geminiText($key, $path, $mime) {
  global $ROM_DBG;
  $ask = 'Write exactly what is said in this audio, in Urdu script with correct Urdu spelling. Do not translate, summarise or add anything. If a part cannot be made out, leave it out. Reply with the spoken words only.';
  $body = json_encode(['contents' => [['parts' => [['text' => $ask], ['inline_data' => ['mime_type' => $mime, 'data' => base64_encode(file_get_contents($path))]]]]], 'generationConfig' => ['temperature' => 0]], JSON_UNESCAPED_UNICODE);
  $end = time() + 40;   // the visitor's browser is waiting, so never spend longer than this
  // only the small fast models: the big ones took 50 to 180 seconds for one clip
  foreach (['gemini-3.5-flash-lite', 'gemini-flash-lite-latest'] as $model) {
    $left = $end - time();
    if ($left < 6) break;
    $ch = curl_init('https://generativelanguage.googleapis.com/v1beta/models/' . $model . ':generateContent');
    curl_setopt_array($ch, [CURLOPT_POST => true, CURLOPT_POSTFIELDS => $body, CURLOPT_HTTPHEADER => ['x-goog-api-key: ' . $key, 'Content-Type: application/json'], CURLOPT_RETURNTRANSFER => true, CURLOPT_CONNECTTIMEOUT => 6, CURLOPT_TIMEOUT => $left]);
    $res = curl_exec($ch); $code = (int)curl_getinfo($ch, CURLINFO_HTTP_CODE); curl_close($ch);
    if ($res === false || $code !== 200) { $ROM_DBG .= $model . ':' . $code . ' | '; continue; }
    $j = json_decode($res, true); $text = '';
    foreach (($j['candidates'][0]['content']['parts'] ?? []) as $part) $text .= $part['text'] ?? '';
    $text = preg_replace('/\[[^\]]*\]/u', ' ', $text);
    $out = [];
    foreach (preg_split('/\s+/u', $text, -1, PREG_SPLIT_NO_EMPTY) as $t) {
      $t = preg_replace("/[^\p{L}\p{M}\p{N}\x27\x{200C}\x{200D}\-]/u", '', $t);
      if ($t !== '') $out[] = $t;
    }
    if (count($out)) return $out;
  }
  return null;
}
// Gives each Gemini word a time: words both engines agree on keep Whisper's time, the rest are spread between them.
function alignWords($gem, $wh) {
  $norm = function ($t) { return mb_strtolower(preg_replace('/[^\p{L}\p{N}]/u', '', $t)); };
  $a = array_map($norm, $gem); $b = array_map(function ($w) use ($norm) { return $norm($w['w']); }, $wh);
  $n = count($a); $m = count($b);
  $L = array_fill(0, $n + 1, array_fill(0, $m + 1, 0));
  for ($i = $n - 1; $i >= 0; $i--) for ($j = $m - 1; $j >= 0; $j--) $L[$i][$j] = $a[$i] === $b[$j] ? $L[$i + 1][$j + 1] + 1 : max($L[$i + 1][$j], $L[$i][$j + 1]);
  $anchor = [];
  for ($i = 0, $j = 0; $i < $n && $j < $m;) {
    if ($a[$i] === $b[$j]) { $anchor[$i] = $j; $i++; $j++; }
    elseif ($L[$i + 1][$j] >= $L[$i][$j + 1]) $i++; else $j++;
  }
  $out = []; $prevEnd = $wh[0]['s'];
  for ($i = 0; $i < $n;) {
    if (isset($anchor[$i])) { $w = $wh[$anchor[$i]]; $out[] = ['w' => $gem[$i], 's' => $w['s'], 'e' => $w['e']]; $prevEnd = $w['e']; $i++; continue; }
    $k = $i; while ($k < $n && !isset($anchor[$k])) $k++;
    $to = $k < $n ? $wh[$anchor[$k]]['s'] : $wh[$m - 1]['e'];
    $to = max($to, $prevEnd + 0.15 * ($k - $i));
    $total = 0; for ($x = $i; $x < $k; $x++) $total += mb_strlen($gem[$x]);
    $t = $prevEnd;
    for (; $i < $k; $i++) { $d = ($to - $prevEnd) * mb_strlen($gem[$i]) / max(1, $total); $out[] = ['w' => $gem[$i], 's' => round($t, 2), 'e' => round($t + $d, 2)]; $t += $d; }
    $prevEnd = $to;
  }
  for ($i = 1; $i < count($out); $i++) { if ($out[$i]['s'] < $out[$i - 1]['s']) $out[$i]['s'] = $out[$i - 1]['s']; if ($out[$i]['e'] < $out[$i]['s']) $out[$i]['e'] = $out[$i]['s'] + 0.15; }
  return $out;
}

// only our own pages may call this
$origin = $_SERVER['HTTP_ORIGIN'] ?? '';
if ($origin !== '') {
  $host = parse_url($origin, PHP_URL_HOST);
  if (!in_array($host, $ALLOWED, true)) out(403, ['error' => 'origin']);
  header('Access-Control-Allow-Origin: ' . $origin);
  header('Vary: Origin');
}
if (($_SERVER['REQUEST_METHOD'] ?? '') === 'OPTIONS') { header('Access-Control-Allow-Methods: POST, GET'); out(204, []); }

if (isset($_GET['ready']) || isset($_GET['ping'])) out(200, ['ok' => groq_key() !== '']);   // 'ready' is used by the site; ad blockers often block 'ping'
if (($_SERVER['REQUEST_METHOD'] ?? '') !== 'POST') out(405, ['error' => 'method']);

$key = groq_key();
if ($key === '') out(503, ['error' => 'not_configured']);

// simple per-IP limit so one visitor cannot use up the free quota
$ip = $_SERVER['REMOTE_ADDR'] ?? 'x';
$rl = sys_get_temp_dir() . '/sc_stt_' . md5($ip . date('YmdH'));
$n = is_file($rl) ? (int)file_get_contents($rl) : 0;
if ($n >= $PER_HOUR) out(429, ['error' => 'limit']);
file_put_contents($rl, (string)($n + 1), LOCK_EX);

if (empty($_FILES['audio']) || $_FILES['audio']['error'] !== UPLOAD_ERR_OK) out(400, ['error' => 'no_audio']);
if ($_FILES['audio']['size'] > $MAX_BYTES) out(413, ['error' => 'too_big']);

// language hint only. (A style prompt made Whisper repeat the prompt instead of transcribing, so none is used.)
$langs = ['urdu' => 'ur', 'roman' => 'ur', 'hindi' => 'hi', 'english' => 'en'];
$mode = $_POST['lang'] ?? '';
$lang = $langs[$mode] ?? ''; $prompt = '';
$ext = strtolower(pathinfo($_FILES['audio']['name'] ?? '', PATHINFO_EXTENSION));
$isWav = ($ext === 'wav');

$fields = [
  'file' => new CURLFile($_FILES['audio']['tmp_name'], $isWav ? 'audio/wav' : 'audio/mp4', $isWav ? 'clip.wav' : 'clip.m4a'),
  'model' => 'whisper-large-v3',
  'response_format' => 'verbose_json',
  'timestamp_granularities[]' => 'word',
  'temperature' => '0',
];
if ($lang !== '') $fields['language'] = $lang;
if ($prompt !== '') $fields['prompt'] = $prompt;

$ch = curl_init('https://api.groq.com/openai/v1/audio/transcriptions');
curl_setopt_array($ch, [
  CURLOPT_POST => true,
  CURLOPT_POSTFIELDS => $fields,
  CURLOPT_HTTPHEADER => ['Authorization: Bearer ' . $key],
  CURLOPT_RETURNTRANSFER => true,
  CURLOPT_CONNECTTIMEOUT => 8,
  CURLOPT_TIMEOUT => 40,
]);
$res = curl_exec($ch);
$code = (int)curl_getinfo($ch, CURLINFO_HTTP_CODE);
curl_close($ch);

if ($res === false || $code !== 200) out(502, ['error' => 'upstream', 'status' => $code]);
$j = json_decode($res, true);
$words = [];
foreach (($j['words'] ?? []) as $w) {
  $t = trim($w['word'] ?? '');
  if ($t === '') continue;
  $words[] = ['w' => $t, 's' => round((float)$w['start'], 2), 'e' => round((float)$w['end'], 2)];
}
$fixed = false; $engine = 'whisper';
$isUrdu = $mode === 'urdu' || $mode === 'roman' || (($mode === '' || $mode === 'auto') && strtolower($j['language'] ?? '') === 'urdu');
if ($isUrdu && count($words) > 0 && ($gkey = gemini_key()) !== '') {
  $gem = geminiText($gkey, $_FILES['audio']['tmp_name'], $isWav ? 'audio/wav' : 'audio/mp4');
  // a reply far shorter or longer than what Whisper heard is a failed one (cut off, or repeating itself)
  if ($gem && count($gem) >= count($words) * 0.5 && count($gem) <= count($words) * 2) { $words = alignWords($gem, $words); $engine = 'gemini'; }
}
if (count($words) > 0 && ($mode === 'roman' || ($mode === 'urdu' && $engine === 'whisper'))) {
  $list = array_map(function ($w) { return $w['w']; }, $words);
  $new = llmWords($key, $list, $mode === 'roman' ? $SYS_ROMAN : $SYS_URDU);
  if ($new && $mode === 'urdu') {   // safety: if the model rewrote too much, keep the original
    $chg = 0; foreach ($new as $i => $t) { if ($t !== $list[$i]) $chg++; }
    if ($chg > count($list) * 0.3) { $ROM_DBG .= 'too many changes ' . $chg . ' | '; $new = null; }
  }
  if ($new) { foreach ($words as $i => $w) $words[$i]['w'] = $new[$i]; $fixed = true; }
}
$resp = ['words' => $words, 'lang' => $j['language'] ?? '', 'roman' => ($mode === 'roman' && $fixed && $ROM_FAILED === 0), 'fixed' => $fixed, 'engine' => $engine, 'failed_pieces' => $ROM_FAILED];
if (($mode === 'roman' || $mode === 'urdu') && (!$fixed || $ROM_FAILED > 0)) { $resp['dbg'] = substr($ROM_DBG, 0, 600); }
if ($isUrdu && $engine === 'whisper' && gemini_key() !== '') $resp['dbg'] = 'gemini not used | ' . substr($ROM_DBG, 0, 600);
out(200, $resp);
