<?php
declare(strict_types=1);
use AiLang\Build\Cache;

ini_set('display_errors', '0');
$root = dirname(__DIR__);
header("Content-Security-Policy: default-src 'self'; base-uri 'none'; frame-ancestors 'none'; object-src 'none'; form-action 'self'");
header('Referrer-Policy: no-referrer');
try {
    require $root.'/ai-lang/jit/Cache.php';
    $app = new Cache($root.'/src', $root.'/var/cache', 'site::handle');
    $app->load(fallback: true);
} catch (Throwable $e) {
    error_log('ai-lang: '.$e->getMessage());
    http_response_code(503);
    header('Content-Type: text/plain; charset=utf-8');
    header('Cache-Control: no-store');
    echo 'Temporarily unavailable.';
}
