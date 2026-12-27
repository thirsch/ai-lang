<?php
namespace AiLang\_http;

function database(): \SQLite3|\PDO
{
    static $db;
    if ($db) return $db;
    $path = defined('AiLang\_http\DB_PATH') ? DB_PATH : getenv('AI_DB');
    if (!$path || !str_starts_with($path, '/')) {
        throw new \RuntimeException('AI_DB must be an absolute path');
    }
    if (class_exists(\PDO::class) && in_array('sqlite', \PDO::getAvailableDrivers(), true)) {
        $db = new \PDO('sqlite:'.$path, null, null, [\PDO::ATTR_ERRMODE => \PDO::ERRMODE_EXCEPTION]);
        $db->exec('PRAGMA busy_timeout = 5000');
    } else {
        $db = new \SQLite3($path);
        $db->enableExceptions(true);
        $db->busyTimeout(5000);
    }
    $db->exec('CREATE TABLE IF NOT EXISTS ai_entries (key TEXT PRIMARY KEY, version INTEGER NOT NULL, data TEXT NOT NULL)');
    return $db;
}

function load(string $key): array
{
    $stmt = database()->prepare('SELECT version,data FROM ai_entries WHERE key=:key');
    if ($stmt instanceof \PDOStatement) {
        $stmt->execute(['key'=>$key]);
        $row = $stmt->fetch(\PDO::FETCH_ASSOC);
    } else {
        $stmt->bindValue(':key', $key, SQLITE3_TEXT);
        $row = $stmt->execute()->fetchArray(SQLITE3_ASSOC);
    }
    if ($row !== false) $row['version'] = (int)$row['version'];
    return $row === false ? ['none' => null] : ['some' => $row];
}

function save(string $key, int|string $expected, string $data): bool
{
    if (!is_int($expected) || $expected < 0 || $expected === PHP_INT_MAX) return false;
    $db = database();
    if ($expected === 0) {
        $stmt = $db->prepare('INSERT OR IGNORE INTO ai_entries VALUES (:key,1,:data)');
    } else {
        $stmt = $db->prepare('UPDATE ai_entries SET version=version+1,data=:data WHERE key=:key AND version=:expected');
        $stmt->bindValue(':expected', $expected, $db instanceof \PDO ? \PDO::PARAM_INT : SQLITE3_INTEGER);
    }
    if ($db instanceof \PDO) {
        $stmt->bindValue(':key', $key, \PDO::PARAM_STR);
        $stmt->bindValue(':data', $data, \PDO::PARAM_STR);
        $stmt->execute();
        return $stmt->rowCount() === 1;
    }
    $stmt->bindValue(':key', $key, SQLITE3_TEXT);
    $stmt->bindValue(':data', $data, SQLITE3_TEXT);
    $stmt->execute();
    return $db->changes() === 1;
}

function now(): int
{
    return (int)floor(microtime(true) * 1000);
}

function random(int|string $limit): array
{
    return is_int($limit) && $limit > 0 ? ['some' => random_int(0, $limit - 1)] : ['none' => null];
}

if (PHP_SAPI !== 'cli') {
    header('Content-Type: application/json; charset=utf-8');
    header('X-Content-Type-Options: nosniff');
    header('Cache-Control: no-store');
    try {
        $body = file_get_contents('php://input', false, null, 0, 1048577);
        if (strlen($body) > 1048576 || (int)($_SERVER['CONTENT_LENGTH'] ?? 0) > 1048576) {
            http_response_code(413);
            exit('{"error":"body too large"}');
        }
        if (!preg_match('//u', $body)) {
            http_response_code(400);
            exit('{"error":"invalid request"}');
        }
        $headers = array_change_key_case(getallheaders(), CASE_LOWER);
        ksort($headers, SORT_STRING);
        $request = ['method' => $_SERVER['REQUEST_METHOD'],
                    'path' => explode('?', $_SERVER['REQUEST_URI'], 2)[0],
                    'headers' => $headers, 'body' => $body];
        $response = HANDLER($request);
        if (!is_int($response['status']) || $response['status'] < 200 || $response['status'] > 599) {
            throw new \RuntimeException('invalid HTTP status');
        }
        http_response_code($response['status']);
        if ($response['html'] ?? false) header('Content-Type: text/html; charset=utf-8');
        if ($_SERVER['REQUEST_METHOD'] !== 'HEAD') echo $response['body'];
    } catch (\Throwable $error) {
        http_response_code(500);
        echo '{"error":"server error"}';
    }
}
