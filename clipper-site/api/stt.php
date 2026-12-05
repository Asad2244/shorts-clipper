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
$MAX_BYTES = 4 * 1024 * 1024;       // one clip's audio is far smaller than this
$PER_HOUR = 60;                     // requests per visitor IP per hour

function out($code, $data) { http_response_code($code); echo json_encode($data, JSON_UNESCAPED_UNICODE); exit; }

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

if (isset($_GET['ping'])) out(200, ['ok' => groq_key() !== '']);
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

$langs = ['urdu' => 'ur', 'hindi' => 'hi', 'english' => 'en'];
$lang = $langs[$_POST['lang'] ?? ''] ?? '';

$fields = [
  'file' => new CURLFile($_FILES['audio']['tmp_name'], 'audio/mp4', 'clip.m4a'),
  'model' => 'whisper-large-v3',
  'response_format' => 'verbose_json',
  'timestamp_granularities[]' => 'word',
  'temperature' => '0',
];
if ($lang !== '') $fields['language'] = $lang;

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
out(200, ['words' => $words, 'lang' => $j['language'] ?? '']);
