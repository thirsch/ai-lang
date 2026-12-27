<?php
declare(strict_types=1);

use AiLang\Build\Cache;

if (PHP_SAPI !== 'cli') {
    http_response_code(404);
    exit;
}

require __DIR__ . '/ai-lang/jit/Cache.php';
require __DIR__ . '/healthcheck.php';

try {
    if (!is_readable(__DIR__ . '/health-auth.json')) {
        throw new RuntimeException('Missing health authentication');
    }
    // A broken candidate must fail before current switches. No stale fallback here.
    $app = new Cache(__DIR__ . '/src', __DIR__ . '/var/cache', 'site::handle');
    $app->prepare();
    $report = allInklHealth(require __DIR__ . '/health-config.php', __DIR__);
    if ($report['status'] !== 'ok') {
        throw new RuntimeException('Failed checks: ' . implode(', ', array_keys($report['checks'], 'failed', true)));
    }
    echo "ai-lang website: CLI checks and compilation passed\n";
} catch (Throwable $e) {
    fwrite(STDERR, $e->getMessage() . PHP_EOL);
    exit(1);
}
