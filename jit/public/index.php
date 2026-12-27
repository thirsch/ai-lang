<?php
declare(strict_types=1);
use AiLang\Build\Cache;

ini_set('display_errors', '0');
$root = dirname(__DIR__);
try {
    require $root.'/ai-lang/jit/Cache.php';
    define('AiLang\_http\DB_PATH', $root.'/var/table.sqlite');
    $app = new Cache($root.'/src', $root.'/var/cache', 'table::handle');
    $app->load(fallback: true);
} catch (Throwable $e) {
    error_log('ai-lang: '.$e->getMessage());
    http_response_code(503);
    header('Content-Type: application/json; charset=utf-8');
    header('Cache-Control: no-store');
    echo '{"error":"application unavailable"}';
}
