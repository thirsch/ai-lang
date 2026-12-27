<?php
declare(strict_types=1);

return [
    'php_minor' => '8.5',
    'auth_file' => __DIR__ . '/health-auth.json', // Shared file: username + password_hash.
    'cache_directory' => __DIR__ . '/health-cache', // Shared directory outside public/.
    'cache_ttl_seconds' => 10, // 1 or 10 seconds; failures are cached as well.
    'required_extensions' => ['json', 'hash', 'pcre', 'SPL'],
    'optional_extensions' => ['tokenizer', 'Zend OPcache'],
    'extension_alternatives' => [],
    'writable_directories' => [
        'cache' => __DIR__ . '/var/cache',
        'health' => __DIR__ . '/health-cache',
    ],
    'database' => null,
];
