<?php
declare(strict_types=1);
namespace AiLang\Build;

use RuntimeException;

require_once __DIR__.'/Parser.php';
require_once __DIR__.'/Checker.php';
require_once __DIR__.'/Emitter.php';

final class CompileError extends RuntimeException {}

final class Compiler
{
    public array $rebuilt = [];

    public function __construct(private Cache $cache) {}

    public function build(array $snapshot, array $previous, ?string $handler): array
    {
        $sources = $snapshot['files'];
        $hashes = $snapshot['hashes'];
        if (!$sources) throw new CompileError('no .ai sources');
        $old = [];
        foreach ($previous as $module) $old[$module['name']] = $module;
        $plan = $parsed = $apis = [];
        $needsServer = false;
        $include = function (string $file) use (&$plan, &$parsed, &$apis, &$needsServer, &$sources, &$hashes, $previous) {
            $digest = $hashes[$file];
            if (($previous[$file]['digest'] ?? null) === $digest) {
                $entry = $previous[$file];
            } else {
                $tree = $parsed[$file] = (new Parser($file, $sources[$file]))->parse();
                $entry = ['digest'=>$digest,'name'=>$tree['name'],'api'=>$tree['api'],'deps'=>$tree['deps']];
            }
            $name = $entry['name'];
            if ($name === 'server' && $file !== '@server') throw new CompileError("$file: reserved module server");
            if (isset($apis[$name])) throw new CompileError("$file: duplicate module $name");
            $plan[$file] = $entry;
            $apis[$name] = $entry['api'];
            if (in_array('server', $entry['deps'], true)) $needsServer = true;
        };
        try {
            foreach (array_keys($hashes) as $file) $include($file);
            if ($needsServer) {
                $sources['@server'] = file_get_contents(__DIR__.'/../stdlib/server.ai');
                $hashes['@server'] = hash('sha256', $sources['@server']);
                $include('@server');
            }
            ksort($apis, SORT_STRING);
            $symbols = new Symbols($apis);
            // Interface changes can affect consumers indirectly (e.g. a record
            // returned by another module). Body-only changes stop at their module.
            $changed = array_diff_key($old, $apis);
            foreach ($plan as $file => $entry) {
                $name = $entry['name'];
                $names = array_intersect_key($symbols->names, $entry['api']['functions']);
                $plan[$file]['names'] = $names;
                if (($old[$name]['api'] ?? null) !== $entry['api'] || ($old[$name]['names'] ?? null) !== $names) {
                    $changed[$name] = true;
                }
            }
            do {
                $before = count($changed);
                foreach ($plan as $entry) {
                    foreach ($entry['deps'] as $dep) {
                        if (isset($changed[$dep])) $changed[$entry['name']] = true;
                    }
                }
            } while (count($changed) !== $before);
            $calls = [];
            foreach ($plan as $file => $entry) {
                if (isset($changed[$entry['name']])) {
                    $parsed[$file] ??= (new Parser($file, $sources[$file]))->parse();
                }
                if (isset($parsed[$file])) $plan[$file]['calls'] = $symbols->check($parsed[$file]);
                $calls += $plan[$file]['calls'];
            }
            $symbols->effects($calls);
            if ($handler !== null) $http = $this->http($handler, $symbols);
        } catch (RuntimeException $error) {
            throw new CompileError($error->getMessage(), 0, $error);
        }

        $emitter = new Emitter($symbols);
        $files = [];
        foreach ($plan as $file => $entry) {
            $name = $entry['name'];
            if (isset($parsed[$file])) {
                $tree = $parsed[$file];
                $object = $this->cache->artifact("module-$name", $emitter->module($tree));
                $plan[$file]['object'] = $object;
                if ($tree['tests']) {
                    $plan[$file]['tests'] = $this->cache->artifact("tests-$name", $emitter->tests($tree['tests']));
                }
                $this->rebuilt[] = $name;
            }
            $files["module:$name"] = $plan[$file]['object'];
        }
        [$runtime,$cli] = explode("// @cli\n", file_get_contents(__DIR__.'/../runtime.php'), 2);
        $files['runtime'] = $this->cache->artifact('runtime', $runtime);
        $files['cli'] = $this->cache->artifact('cli', "<?php\ndeclare(strict_types=1);\nnamespace AiLang;\nuse RuntimeException;\n".$cli);
        $schema = "<?php\nnamespace AiLang;\nconst RECORDS = ".var_export($symbols->records, true)
            .";\nconst UNIONS = ".var_export($symbols->unions, true).";\n";
        $files['schema'] = $this->cache->artifact('schema', $schema);
        if (isset($http)) $files['http'] = $this->cache->artifact('http', $http);
        return compact('files','plan');
    }

    private function http(string $handler, Symbols $symbols): string
    {
        $fn = $symbols->functions[$handler] ?? null;
        if (!$fn || $fn['port'] || $fn['generics'] || array_values($fn['params']) !== ['server::Request']
            || !in_array($fn['result'], ['server::Response', 'server::WebResponse'], true)) {
            throw new CompileError("$handler: expected server::Request and server::Response or server::WebResponse");
        }
        $params = ['$request'];
        foreach ($fn['effects'] as $port) {
            if (!in_array($port, ['server::load','server::save','server::now','server::random'], true)) {
                throw new CompileError("unsupported HTTP port $port");
            }
            $params[] = var_export('AiLang\\_http\\'.explode('::', $port)[1], true);
        }
        $call = '\\'.$symbols->names[$handler].'('.implode(', ', $params).')';
        return str_replace('HANDLER($request)', $call, file_get_contents(__DIR__.'/../stdlib/http.php'));
    }
}
