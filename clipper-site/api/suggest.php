<?php
// YouTube search suggestions ("what people type"), fetched on the server so the browser has no CORS problem.
// No key, no cost. Limits: 120 requests per IP per hour, short queries only.
header('Content-Type: application/json; charset=utf-8');
$allowed = ['https://clipper.goodmoneysource.com', 'https://apksmok.com', 'https://www.apksmok.com'];
$origin = $_SERVER['HTTP_ORIGIN'] ?? '';
if ($origin !== '') {
  if (!in_array($origin, $allowed, true)) { http_response_code(403); echo '{"error":"origin"}'; exit; }
  header('Access-Control-Allow-Origin: ' . $origin); header('Vary: Origin');
}
if (($_SERVER['REQUEST_METHOD'] ?? '') === 'OPTIONS') { header('Access-Control-Allow-Headers: Content-Type'); exit; }
$q = trim((string)($_GET['q'] ?? ''));
if ($q === '' || mb_strlen($q) > 80) { http_response_code(400); echo '{"error":"query"}'; exit; }
$hl = preg_match('/^[a-z]{2}$/', (string)($_GET['hl'] ?? '')) ? $_GET['hl'] : 'en';
$ip = $_SERVER['REMOTE_ADDR'] ?? '0';
$f = sys_get_temp_dir() . '/sg_' . md5($ip) . '.json'; $now = time();
$d = @json_decode(@file_get_contents($f), true);
if (!is_array($d) || ($d['t'] ?? 0) < $now - 3600) $d = ['t' => $now, 'n' => 0];
if (++$d['n'] > 120) { http_response_code(429); echo '{"error":"limit"}'; exit; }
@file_put_contents($f, json_encode($d));
$url = 'https://suggestqueries.google.com/complete/search?client=firefox&ds=yt&hl=' . $hl . '&q=' . rawurlencode($q);
$ch = curl_init($url);
curl_setopt_array($ch, [CURLOPT_RETURNTRANSFER => 1, CURLOPT_TIMEOUT => 8, CURLOPT_USERAGENT => 'Mozilla/5.0 (compatible; ShortsClipperTools)']);
$r = curl_exec($ch); curl_close($ch);
$j = is_string($r) ? json_decode($r, true) : null;
$out = (is_array($j) && isset($j[1]) && is_array($j[1])) ? array_slice(array_map('strval', $j[1]), 0, 12) : [];
echo json_encode(['q' => $q, 's' => $out], JSON_UNESCAPED_UNICODE);
