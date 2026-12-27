<?php
declare(strict_types=1);
use AiLang\Build\Cache;

require __DIR__.'/Cache.php';
try {
    $action = $argv[1] ?? '';
    if (!isset($argv[3]) || !in_array($action, ['build','test','run'], true)) {
        throw new RuntimeException("usage: php cli.php build SRC CACHE [HTTP_HANDLER]\n"
            ."       php cli.php test SRC CACHE\n"
            ."       php cli.php run SRC CACHE module::function [args] [--replay steps]");
    }
    $cache = new Cache($argv[2], $argv[3], $action === 'build' ? ($argv[4] ?? null) : null);
    if ($action === 'build') {
        $active = $cache->prepare();
        echo json_encode(['id'=>$active['id'], 'rebuilt'=>$cache->rebuilt, 'files'=>$active['files']],
                         JSON_PRETTY_PRINT | JSON_THROW_ON_ERROR).PHP_EOL;
    } else {
        $cache->load(false, true);
        AiLang\main([$argv[0], $action, ...array_slice($argv, 4)]);
    }
} catch (Throwable $e) {
    fwrite(STDERR, $e->getMessage().PHP_EOL);
    exit(1);
}
