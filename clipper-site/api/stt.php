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
$ROM_DBG = '';
$SYS_ROMAN = 'You turn speech-recognition output into clean Roman Urdu captions. The input is a JSON array of words from a spoken Urdu transcript (Urdu script; English words may appear in Urdu script or be misspelled). A machine recognised the speech, so some words are wrong. Step 1: using the whole sentence as context, replace a word ONLY when it is clearly a mistake or makes no sense, with the word that was most likely said (for example an English word like kitchen that was written as cushion). Step 2: write every word in Roman Urdu (Latin letters) the way people type it in chat: main, hai, kya, nahi, aap, zindagi, shukriya. English words stay in normal English spelling. Reply with JSON only: {"words":[...]} with EXACTLY the same number of items in the same order, one word for each input word, no punctuation.';
$SYS_URDU = 'You fix speech-recognition mistakes in an Urdu transcript. The input is a JSON array of words in Urdu script. Using the whole sentence as context, replace a word ONLY when it is clearly wrong or makes no sense, with the word that was most likely said (this includes English words spoken inside Urdu that were misheard, for example the Urdu-script word for cushion when the story is about a kitchen with a stove: the speaker said kitchen, so write it as کچن). Do not rewrite, reorder, add or remove anything else. Keep Urdu script (English loanwords stay in Urdu script). Reply with JSON only: {"words":[...]} with EXACTLY the same number of items in the same order.';
function llmWords($key, $list, $sys) {
  global $ROM_DBG;
  foreach (['llama-3.3-70b-versatile', 'openai/gpt-oss-120b', 'llama-3.1-8b-instant'] as $model) {
    $payload = ['model' => $model, 'temperature' => 0, 'response_format' => ['type' => 'json_object'],
      'messages' => [['role' => 'system', 'content' => $sys], ['role' => 'user', 'content' => json_encode(['words' => $list], JSON_UNESCAPED_UNICODE)]]];
    $ch = curl_init('https://api.groq.com/openai/v1/chat/completions');
    curl_setopt_array($ch, [CURLOPT_POST => true, CURLOPT_POSTFIELDS => json_encode($payload, JSON_UNESCAPED_UNICODE), CURLOPT_HTTPHEADER => ['Authorization: Bearer ' . $key, 'Content-Type: application/json'], CURLOPT_RETURNTRANSFER => true, CURLOPT_CONNECTTIMEOUT => 8, CURLOPT_TIMEOUT => 25]);
    $res = curl_exec($ch); $code = (int)curl_getinfo($ch, CURLINFO_HTTP_CODE); curl_close($ch);
    if ($res === false || $code !== 200) { $ROM_DBG .= $model . ':' . $code . ' ' . substr((string)$res, 0, 120) . ' | '; continue; }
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

function groq_key() {
  $k = getenv('GROQ_API_KEY');
  if (!$k) { $f = dirname(__DIR__, 2) . '/groq_key.txt'; if (is_readable($f)) $k = trim(file_get_contents($f)); }
  return $k ?: '';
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
$fixed = false;
if (count($words) > 0 && ($mode === 'roman' || $mode === 'urdu')) {
  $list = array_map(function ($w) { return $w['w']; }, $words);
  $new = llmWords($key, $list, $mode === 'roman' ? $SYS_ROMAN : $SYS_URDU);
  if ($new && $mode === 'urdu') {   // safety: if the model rewrote too much, keep the original
    $chg = 0; foreach ($new as $i => $t) { if ($t !== $list[$i]) $chg++; }
    if ($chg > count($list) * 0.3) { $ROM_DBG .= 'too many changes ' . $chg . ' | '; $new = null; }
  }
  if ($new) { foreach ($words as $i => $w) $words[$i]['w'] = $new[$i]; $fixed = true; }
}
$resp = ['words' => $words, 'lang' => $j['language'] ?? '', 'roman' => ($mode === 'roman' && $fixed), 'fixed' => $fixed];
if (($mode === 'roman' || $mode === 'urdu') && !$fixed) { $resp['dbg'] = $ROM_DBG; }
out(200, $resp);
