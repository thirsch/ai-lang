<?php
declare(strict_types=1);
namespace AiLang\Build;

use RuntimeException;

final class SyntaxError extends RuntimeException {}

final class Expr
{
    public mixed $type = null;

    public function __construct(
        public string $op,
        public mixed $data,
        public array $args,
        public int $line,
    ) {}
}

/** Source syntax from ai.lark. Only interfaces and dependency names are cached. */
final class Parser
{
    private const TOKENS = <<<'RX'
~\G(?:
    [\x20\t\r\n]+ | //[^\r\n]* |
    "(?:[^"\\\x00-\x1f]|\\["\\nrt])*" |
    [a-zA-Z][a-zA-Z0-9_]* | (?:0|[1-9][0-9]*)(?:\.[0-9]{1,6})? |
    :: | => | == | != | <= | >= | \|\| | && | \+\+ |
    [@;#$(),:{}\[\].?!=|+*<>\x7e-]
)~x
RX;
    private const KEYWORDS = ['true','false','case','map','fold','keep','sort','dict','parse','Dict','Set'];
    private const BUILTINS = [
        'I','D','S','B','ok','err','some','none','len','at','div','mod','str','range','join','decimal',
        'lookup','put','omit','keys','vals','set','incl','excl','members','has','slice','reverse',
        'replace','removeAt','json',
    ];
    private const PREC = ['||'=>1,'&&'=>2,'=='=>3,'!='=>3,'<'=>3,'>'=>3,'<='=>3,'>='=>3,
                          '+'=>4,'-'=>4,'++'=>4,'*'=>5];
    private int $index = 0;
    private array $tokens = [];
    private array $lines = [];
    private array $defined = [];
    private array $parameters = [];
    private array $deps = [];
    private string $module;

    public function __construct(private string $file, string $text)
    {
        if (!preg_match('//u', $text)) throw new SyntaxError("$file: invalid UTF-8");
        $line = 1;
        $length = strlen($text);
        for ($offset = 0; $offset < $length; $offset += strlen($token)) {
            if (!preg_match(self::TOKENS, $text, $match, 0, $offset)) {
                throw new SyntaxError("$file:$line: invalid token");
            }
            $token = $match[0];
            if (str_starts_with($token, '//') || trim($token) === '') {
                $line += substr_count($token, "\n");
                continue;
            }
            $this->tokens[] = $token;
            $this->lines[] = $line;
        }
        $this->lines[] = $line;
    }

    private function error(string $message): never
    {
        throw new SyntaxError("{$this->file}:{$this->lines[$this->index]}: $message");
    }

    private function peek(int $ahead = 0): string
    {
        return $this->tokens[$this->index + $ahead] ?? '';
    }

    private function take(string $token): bool
    {
        if ($this->peek() !== $token) return false;
        ++$this->index;
        return true;
    }

    private function need(string $token): void
    {
        if (!$this->take($token)) $this->error("expected '$token', got '{$this->peek()}'");
    }

    private function name(bool $upper = false): string
    {
        $s = $this->peek();
        if (!preg_match($upper ? '/^[A-Z]/' : '/^[a-z]/', $s) || in_array($s, self::KEYWORDS, true)) {
            $this->error("expected identifier, got '$s'");
        }
        ++$this->index;
        return $s;
    }

    private function define(bool $upper): string
    {
        $name = $this->name($upper);
        if (isset($this->defined[$name]) || in_array($name, self::BUILTINS, true)) {
            $this->error("duplicate or reserved name $name");
        }
        $this->defined[$name] = true;
        return $this->module.'::'.$name;
    }

    private function ref(?bool $upper = null): string
    {
        $prefix = null;
        if ($this->peek(1) === '::') {
            $prefix = $this->name();
            $this->need('::');
            if ($prefix !== $this->module) $this->deps[$prefix] = true;
        }
        $name = $this->name($upper ?? (bool)preg_match('/^[A-Z]/', $this->peek()));
        if ($prefix === $this->module && in_array($prefix.'::'.$name, $this->parameters, true)) {
            $this->error('type parameters must be unqualified');
        }
        if ($prefix === null && in_array($name, self::BUILTINS, true)) return $name;
        return ($prefix ?? $this->module).'::'.$name;
    }

    private function simple(): string|array
    {
        $kind = $this->take('Dict') ? 'dict' : ($this->take('Set') ? 'set' : 'list');
        if ($kind === 'list' && $this->peek() !== '[') return $this->ref(true);
        $this->need('[');
        $value = $this->type();
        $this->need(']');
        return [$kind, $value];
    }

    private function type(): string|array
    {
        $t = $this->simple();
        if ($this->take('?')) return ['?', $t];
        if ($this->take('!')) return ['!', $t, $this->simple()];
        return $t;
    }

    private function fields(bool $types): array
    {
        $fields = [];
        do {
            $key = $this->name();
            if (isset($fields[$key])) $this->error("duplicate field or parameter $key");
            $this->need(':');
            $fields[$key] = $types ? $this->type() : $this->expr();
        } while ($this->take(','));
        return $fields;
    }

    private function typeParameters(): array
    {
        $params = [];
        do {
            $param = $this->name(true);
            $qualified = $this->module.'::'.$param;
            if (in_array($param, self::BUILTINS, true) || in_array($qualified, $params, true)) {
                $this->error("invalid type parameter $param");
            }
            $params[] = $qualified;
        } while ($this->take(','));
        $this->need(']');
        return $params;
    }

    public function parse(): array
    {
        $this->need('@');
        $name = $this->module = $this->name();
        $this->need(';');
        $records = $unions = $functions = $bodies = $tests = $templates = $instances = [];
        while ($this->peek() !== '') {
            if ($this->take('#')) {
                $samples = [$this->sample(true)];
                if ($this->take('~')) {
                    $this->need('[');
                    if ($this->peek() !== ']') {
                        do { $samples[] = $this->sample(false); } while ($this->take(','));
                    }
                    $this->need(']');
                }
                $tests[] = $samples;
            } elseif (preg_match('/^[A-Z]/', $this->peek())) {
                $key = $this->define(true);
                if ($this->take('[')) {
                    $params = $this->parameters = $this->typeParameters();
                    if ($this->take('{')) {
                        $templates[$key] = [$params, $this->fields(true), false];
                        $this->need('}');
                    } else {
                        $this->need('=');
                        $variants = [];
                        do {
                            $tag = $this->name(true);
                            if (array_key_exists($tag, $variants) || in_array($tag, self::BUILTINS, true)) {
                                $this->error("invalid variant $tag");
                            }
                            $variants[$tag] = null;
                            if ($this->take('(')) {
                                $variants[$tag] = $this->type();
                                $this->need(')');
                            }
                        } while ($this->take('|'));
                        $templates[$key] = [$params, $variants, true];
                    }
                    $this->parameters = [];
                } elseif ($this->take('{')) {
                    $records[$key] = $this->fields(true);
                    $this->need('}');
                } else {
                    $this->need('=');
                    if ($this->peek(1) === '[' || $this->peek(1) === '::') {
                        $base = $this->ref(true);
                        $this->need('[');
                        $args = [];
                        do { $args[] = $this->type(); } while ($this->take(','));
                        $this->need(']');
                        $tags = [];
                        if ($this->take('(')) {
                            do { $tags[] = $this->define(true); } while ($this->take(','));
                            $this->need(')');
                        }
                        $instances[$key] = [$base, $args, $tags];
                    } else {
                        do {
                            $tag = $this->define(true);
                            $payload = null;
                            if ($this->take('(')) {
                                $payload = $this->type();
                                $this->need(')');
                            }
                            $unions[$key][$tag] = $payload;
                        } while ($this->take('|'));
                    }
                }
            } else {
                $port = $this->take('$');
                $key = $this->define(false);
                $generics = $this->parameters = !$port && $this->take('[') ? $this->typeParameters() : [];
                $this->need('(');
                $params = $this->peek() === ')' ? [] : $this->fields(true);
                $this->need(')');
                $this->need(':');
                $result = $this->type();
                $effects = [];
                if (!$port && $this->take('~')) {
                    do { $effects[] = $this->ref(false); } while ($this->take(','));
                    sort($effects, SORT_STRING);
                    if (array_unique($effects) !== $effects) $this->error('duplicate effect');
                }
                $functions[$key] = compact('port','params','result','effects','generics');
                if (!$port) {
                    $this->need('=');
                    $bodies[$key] = $this->expr();
                }
                $this->parameters = [];
            }
            $this->need(';');
        }
        foreach (array_merge(array_column($templates, 0), array_column($functions, 'generics')) as $params) {
            foreach ($params as $param) {
                if (isset($this->defined[explode('::', $param)[1]])) $this->error("invalid type parameter $param");
            }
        }
        $api = compact('records','unions','functions','templates','instances');
        $deps = array_keys($this->deps);
        return compact('name','api','deps','bodies','tests');
    }

    private function sample(bool $local): array
    {
        $line = $this->lines[$this->index];
        if ($local && $this->peek(1) === '::') $this->error('test must reference a local function');
        $name = $this->ref(false);
        $this->need('(');
        $call = new Expr('call', $name, $this->args(')'), $line);
        $this->need('=');
        return [$call, $this->expr()];
    }

    private function args(string $end, bool $dict = false): array
    {
        $args = [];
        if ($this->take($end)) return [];
        do {
            $args[] = $this->expr();
            if ($dict) {
                $this->need(':');
                $args[] = $this->expr();
            }
        } while ($this->take(','));
        $this->need($end);
        return $args;
    }

    private function expr(int $min = 1): Expr
    {
        $line = $this->lines[$this->index];
        $token = $this->peek();
        if ($this->take('-') || $this->take('!')) {
            $left = new Expr('unary', $token, [$this->expr(6)], $line);
        } else {
            $left = $this->atom($line);
            while (true) {
                if ($this->take('?')) {
                    $left = new Expr('unwrap', null, [$left], $line);
                } elseif ($this->take('.')) {
                    if ($this->take('{')) {
                        $fields = $this->fields(false);
                        $this->need('}');
                        $left = new Expr('update', array_keys($fields), [$left, ...array_values($fields)], $line);
                    } else {
                        $left = new Expr('field', $this->name(), [$left], $line);
                    }
                } else break;
            }
        }
        $compared = false;
        while (($prec = self::PREC[$this->peek()] ?? 0) >= $min) {
            if ($prec === 3 && $compared) $this->error('chained comparison');
            if ($prec === 3) $compared = true;
            $operator = $this->tokens[$this->index++];
            $left = new Expr('binary', $operator, [$left, $this->expr($prec + 1)], $line);
        }
        return $left;
    }

    private function atom(int $line): Expr
    {
        $token = $this->peek();
        if (preg_match('/^[0-9]/', $token)) {
            ++$this->index;
            return new Expr(str_contains($token, '.') ? 'D' : 'I', $token, [], $line);
        }
        if (str_starts_with($token, '"')) {
            ++$this->index;
            return new Expr('S', json_decode($token, true, 512, JSON_THROW_ON_ERROR), [], $line);
        }
        if ($this->take('true') || $this->take('false')) return new Expr('B', $token === 'true', [], $line);
        if ($this->take('[')) return new Expr('list', null, $this->args(']'), $line);
        if ($this->take('(')) {
            $e = $this->expr();
            $this->need(')');
            return $e;
        }
        if ($this->take('{')) {
            $steps = [];
            while (true) {
                $start = $this->lines[$this->index];
                if ($this->peek(1) === '=') {
                    $key = $this->name();
                    $this->need('=');
                    $steps[] = new Expr('bind', $key, [$this->expr()], $start);
                } else {
                    $first = $this->expr();
                    if ($this->take('}')) {
                        $steps[] = $first;
                        return new Expr('block', null, $steps, $line);
                    }
                    $this->need('=>');
                    $steps[] = new Expr('guard', null, [$first, $this->expr()], $start);
                }
                $this->need(';');
            }
        }
        if ($this->take('case')) {
            $this->need('(');
            $args = [$this->expr()];
            $this->need(')');
            $this->need('{');
            $arms = [];
            do {
                $tag = $this->ref();
                $binding = null;
                if ($this->take('(')) {
                    $binding = $this->name();
                    $this->need(')');
                }
                $this->need(':');
                $arms[] = [$tag, $binding];
                $args[] = $this->expr();
            } while ($this->take(','));
            $this->need('}');
            return new Expr('match', $arms, $args, $line);
        }
        if (in_array($token, ['fold','map','keep','sort'], true)) {
            ++$this->index;
            $this->need('(');
            $args = [$this->expr()];
            $this->need(',');
            $names = [];
            if ($token === 'fold') {
                $args[] = $this->expr();
                $this->need(',');
                $names[] = $this->name();
                $this->need(',');
            }
            $names[] = $this->name();
            $this->need(':');
            $args[] = $this->expr();
            $this->need(')');
            return new Expr($token, $names, $args, $line);
        }
        if ($this->take('dict')) {
            $this->need('(');
            return new Expr('dict', null, $this->args(')', true), $line);
        }
        if ($this->take('parse')) {
            $this->need('(');
            $type = $this->simple();
            $this->need(',');
            $data = $this->expr();
            $this->need(')');
            return new Expr('parse', $type, [$data], $line);
        }
        $qualified = $this->peek(1) === '::';
        $upper = preg_match('/^[A-Z]/', $this->peek($qualified ? 2 : 0));
        $key = $this->ref();
        if ($upper && $this->take('{')) {
            $fields = $this->fields(false);
            $this->need('}');
            return new Expr('record', [$key, array_keys($fields)], array_values($fields), $line);
        }
        if ($upper) {
            $args = [];
            if ($this->take('(')) {
                $args[] = $this->expr();
                $this->need(')');
            }
            return new Expr('tag', $key, $args, $line);
        }
        if ($this->take('(')) {
            $op = in_array($key, ['some','none','ok','err'], true) ? 'tag' : 'call';
            return new Expr($op, $key, $this->args(')'), $line);
        }
        if ($qualified) $this->error('qualified variable');
        return new Expr('var', $token, [], $line);
    }
}
