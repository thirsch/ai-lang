<?php
declare(strict_types=1);
namespace AiLang\Build;

use RuntimeException;
use Throwable;

/**
 * One private cache per application. A request loads exactly one immutable
 * generation. The compiler classes are not loaded on a cache hit.
 */
final class Cache
{
    private const COMPILER = ['Cache.php','Parser.php','Checker.php','Emitter.php','Compiler.php',
                               '../runtime.php','../stdlib/http.php','../stdlib/server.ai'];
    private string $src;
    private string $dir;
    public array $rebuilt = [];
    public bool $stale = false;

    public function __construct(string $source, string $cache, private ?string $handler = null)
    {
        if (PHP_INT_SIZE !== 8) throw new RuntimeException('64-bit PHP required');
        if (!is_dir($cache) && !@mkdir($cache, 0700, true) && !is_dir($cache)) {
            throw new RuntimeException('cannot create private ai-lang cache');
        }
        $this->src = realpath($source) ?: throw new RuntimeException('missing source directory');
        $this->dir = realpath($cache) ?: throw new RuntimeException('missing cache directory');
        if (!is_dir($this->src) || $this->src === $this->dir) throw new RuntimeException('invalid source directory');
    }

    private static function read(string $path): string
    {
        $data = @file_get_contents($path);
        if ($data === false) throw new RuntimeException("cannot read $path");
        return $data;
    }

    private function snapshot(): array
    {
        clearstatcache();
        if (is_file($this->src.'/.uploading')) throw new RuntimeException('source upload in progress');
        $files = $hashes = [];
        $iter = new \RecursiveIteratorIterator(new \RecursiveDirectoryIterator(
            $this->src, \FilesystemIterator::SKIP_DOTS
        ));
        foreach ($iter as $entry) {
            if ($entry->getExtension() !== 'ai') continue;
            if ($entry->isLink() || !$entry->isFile()) throw new RuntimeException('expected regular .ai files');
            $path = $entry->getPathname();
            $key = substr($path, strlen($this->src) + 1);
            $files[$key] = self::read($path);
            $hashes[$key] = hash('sha256', $files[$key]);
        }
        ksort($hashes, SORT_STRING);
        $version = hash_init('sha256');
        hash_update($version, 'ai-lang/0.3:'.PHP_VERSION_ID);
        foreach (self::COMPILER as $file) {
            hash_update($version, hash('sha256', self::read(__DIR__.'/'.$file)));
        }
        $compiler = hash_final($version);
        $id = hash('sha256', json_encode([$compiler, $this->handler, $hashes], JSON_THROW_ON_ERROR));
        return compact('id','compiler','files','hashes');
    }

    private function atomic(string $name, string $data): void
    {
        $tmp = $this->dir.'/.tmp-'.bin2hex(random_bytes(12));
        try {
            if (file_put_contents($tmp, $data) !== strlen($data) || !rename($tmp, $this->dir.'/'.$name)) {
                throw new RuntimeException("cannot publish $name");
            }
        } finally {
            if (is_file($tmp)) @unlink($tmp);
        }
    }

    public function artifact(string $label, string $code): string
    {
        $name = $label.'-'.hash('sha256', $code).'.php';
        $path = $this->dir.'/'.$name;
        if (!is_file($path)) $this->atomic($name, $code);
        if (str_starts_with($label, 'module-') && !((require $path) instanceof \Closure)) {
            throw new RuntimeException("invalid module $label");
        }
        if (function_exists('token_get_all')) token_get_all($code, TOKEN_PARSE);
        return $name;
    }

    private function active(): ?array
    {
        $path = $this->dir.'/current.json';
        if (!is_file($path)) return null;
        $active = json_decode(self::read($path), true, 512, JSON_THROW_ON_ERROR);
        if (!preg_match('/^plan-[a-f0-9]{64}\.json$/D', $active['plan']) || !is_file($this->dir.'/'.$active['plan'])) {
            return null;
        }
        foreach ($active['files'] as $name) {
            if (!preg_match('/^[a-zA-Z0-9_-]+-[a-f0-9]{64}\.php$/D', $name)) {
                throw new RuntimeException('invalid cache manifest');
            }
            if (!is_file($this->dir.'/'.$name)) return null;
        }
        return $active;
    }

    private function cached(array $snapshot, ?array $old, bool $fallback): ?array
    {
        if (!$old) return null;
        if ($snapshot['id'] === $old['id']) return $old;
        if ($fallback && $this->handler === $old['handler'] &&
            @file_get_contents($this->dir.'/failed') === $snapshot['id']) {
            $this->stale = true;
            return $old;
        }
        return null;
    }

    public function prepare(bool $fallback = false): array
    {
        $this->rebuilt = [];
        $this->stale = false;
        $old = $this->active();
        if ($fallback && $old && $old['handler'] === $this->handler && is_file($this->src.'/.uploading')) {
            $this->stale = true;
            return $old;
        }
        $lock = null;
        try {
            $snapshot = $this->snapshot();
            if ($hit = $this->cached($snapshot, $old, $fallback)) return $hit;
            $lock = fopen($this->dir.'/build.lock', 'c');
            if (!$lock || !flock($lock, LOCK_EX)) throw new RuntimeException('cannot lock cache');
            // The previous lock holder may already have published this version.
            $snapshot = $this->snapshot();
            $old = $this->active();
            if ($hit = $this->cached($snapshot, $old, $fallback)) return $hit;
            require_once __DIR__.'/Compiler.php';
            $previous = [];
            if ($old && $old['compiler'] === $snapshot['compiler']) {
                $previous = json_decode(self::read($this->dir.'/'.$old['plan']), true, 512, JSON_THROW_ON_ERROR);
            }
            $compiler = new Compiler($this);
            $result = $compiler->build($snapshot, $previous, $this->handler);
            $this->rebuilt = $compiler->rebuilt;
            $data = json_encode($result['plan'], JSON_THROW_ON_ERROR);
            $plan = 'plan-'.hash('sha256', $data).'.json';
            $this->atomic($plan, $data);
            $next = ['id'=>$snapshot['id'], 'compiler'=>$snapshot['compiler'], 'handler'=>$this->handler,
                     'plan'=>$plan, 'files'=>$result['files']];
            if ($this->snapshot()['id'] !== $next['id']) throw new RuntimeException('sources changed during build');
            $this->atomic('current.json', json_encode($next, JSON_THROW_ON_ERROR | JSON_PRETTY_PRINT));
            @unlink($this->dir.'/failed');
            return $next;
        } catch (Throwable $e) {
            if (!$fallback || !$old || $old['handler'] !== $this->handler) throw $e;
            $this->stale = true;
            error_log('ai-lang: keeping previous generation: '.$e->getMessage());
            if ($e instanceof CompileError) {
                try { $this->atomic('failed', $snapshot['id']); } catch (Throwable) { /* serve the old build */ }
            }
            return $old;
        } finally {
            if (is_resource($lock)) fclose($lock);
        }
    }

    /** Load at most once per PHP request. */
    public function load(bool $fallback = false, bool $cli = false): void
    {
        $active = $this->prepare($fallback);
        $files = $active['files'];
        $dir = $this->dir.'/';
        require $dir.$files['runtime'];
        require $dir.$files['schema'];
        foreach ($files as $key => $file) {
            if (str_starts_with($key, 'module:')) (require $dir.$file)();
        }
        if ($cli) {
            $plan = json_decode(self::read($dir.$active['plan']), true, 512, JSON_THROW_ON_ERROR);
            $functions = $signatures = $effects = $tests = [];
            foreach ($plan as $module) {
                $functions += $module['names'];
                foreach ($module['api']['functions'] as $key => $fn) {
                    if (!$fn['generics']) $signatures[$key] = [array_values($fn['params']), $fn['result']];
                    $effects[$key] = $fn['effects'];
                }
                if (isset($module['tests'])) array_push($tests, ...require $dir.$module['tests']);
            }
            define('AiLang\FUNCTIONS', $functions);
            define('AiLang\SIGNATURES', $signatures);
            define('AiLang\EFFECTS', $effects);
            define('AiLang\TESTS', $tests);
            require $dir.$files['cli'];
        } elseif (isset($files['http'])) {
            require $dir.$files['http'];
        }
    }
}
