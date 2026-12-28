<?php
declare(strict_types=1);
namespace AiLang\Build;

/** Emit static PHP functions. Only validated identifiers become PHP names.
 *  All data, including string literals, goes through var_export. */
final class Emitter
{
    private string $code = '';
    private int $depth = 0;
    private array $used = [], $ports = [];

    public function __construct(private Symbols $symbols) {}

    private function line(string $text): void
    {
        $this->code .= str_repeat('    ', $this->depth).$text."\n";
    }

    private function variable(string $hint): string
    {
        $name = $hint;
        for ($i = 2; isset($this->used[$name]); ++$i) $name = $hint.'_'.$i;
        $this->used[$name] = true;
        return '$'.$name;
    }

    private function save(string $expr, string $hint = 'value'): string
    {
        $var = $this->variable($hint);
        $this->line("$var = $expr;");
        return $var;
    }

    private static function hint($type, array $generics): string
    {
        if (in_array($type, $generics, true)) return 'mixed';
        return match ($type) {
            'I' => 'int|string', 'S','D' => 'string', 'B' => 'bool', default => 'array',
        };
    }

    public function module(array $module): string
    {
        $name = $module['name'];
        // Loading a candidate parses all its PHP without registering its functions.
        // Only the chosen generation invokes these initializers.
        $this->code = "<?php\ndeclare(strict_types=1);\nnamespace AiLang\\$name;\n\nreturn static function (): void {\n";
        $this->depth = 1;
        foreach ($module['bodies'] as $key => $body) {
            $fn = $this->symbols->functions[$key];
            $this->used = ['this'=>true];
            $params = $env = $this->ports = [];
            foreach ($fn['params'] as $param => $type) {
                $env[$param] = $this->variable($param);
                $params[] = self::hint($type, $fn['generics']).' '.$env[$param];
            }
            foreach ($fn['effects'] as $port) {
                $this->ports[$port] = $this->variable(explode('::', $port)[1]);
                $params[] = 'callable '.$this->ports[$port];
            }
            $local = substr(strrchr($this->symbols->names[$key], '\\'), 1);
            $this->line("function $local(".implode(', ', $params).'): '.self::hint($fn['result'], $fn['generics']));
            $this->line('{');
            ++$this->depth;
            $this->write($body, $env);
            --$this->depth;
            $this->line('}');
            $this->code .= "\n";
        }
        return $this->code."};\n";
    }

    private function write(Expr $e, array $env, ?string $dest = null): void
    {
        $a = $e->args;
        if ($e->op === 'block') {
            $last = array_pop($a);
            $nested = 0;
            foreach ($a as $step) {
                if ($step->op === 'bind') {
                    $var = $this->variable($step->data);
                    $this->write($step->args[0], $env, $var);
                    $env[$step->data] = $var;
                    continue;
                }
                $test = $this->expr($step->args[0], $env);
                $this->line("if ($test) {");
                ++$this->depth;
                $this->write($step->args[1], $env, $dest);
                --$this->depth;
                if ($dest === null) {
                    $this->line('}');
                } else {
                    $this->line('} else {');
                    ++$this->depth;
                    ++$nested;
                }
            }
            $this->write($last, $env, $dest);
            while ($nested-- > 0) {
                --$this->depth;
                $this->line('}');
            }
        } elseif ($e->op === 'match') {
            $value = $this->stable($a[0], $env);
            $this->line("switch (\\array_key_first($value)) {");
            ++$this->depth;
            foreach ($e->data as $i => [$tag,$binder]) {
                $this->line("case '$tag':");
                ++$this->depth;
                $scope = $env;
                if ($binder !== null) $scope[$binder] = $this->save("{$value}['$tag']", $binder);
                $this->write($a[$i+1], $scope, $dest);
                if ($dest !== null) $this->line('break;');
                --$this->depth;
            }
            --$this->depth;
            $this->line('}');
        } else {
            $value = $this->expr($e, $env);
            $this->line($dest === null ? "return $value;" : "$dest = $value;");
        }
    }

    private function stable(Expr $e, array $env): string
    {
        $value = $this->expr($e, $env);
        if (preg_match('/^\$\w+$/D', $value) || $e->op === 'unwrap') return $value;
        $hint = $e->op === 'call' ? explode('::', $e->data)[1] ?? $e->data : 'value';
        return $this->save($value, $hint);
    }

    private function loop(Expr $e, array $env): string
    {
        $a = $e->args;
        $names = $e->data;
        $seq = $e->op === 'fold' ? $this->stable($a[0], $env) : $this->expr($a[0], $env);
        if ($e->op === 'fold') {
            $out = $this->save($this->expr($a[1], $env), $names[0]);
            $env[$names[0]] = $out;
        } else {
            $out = $this->save('[]', 'items');
        }
        $item = $env[end($names)] = $this->variable(end($names));
        $this->line("foreach ($seq as $item) {");
        ++$this->depth;
        $body = end($a);
        if ($e->op === 'keep') {
            $test = $this->expr($body, $env);
            $this->line("if ($test) {$out}[] = $item;");
        } elseif ($e->op === 'sort') {
            $key = $this->expr($body, $env);
            $this->line("{$out}[] = [$key, $item];");
        } else {
            $this->write($body, $env, $out.($e->op === 'fold' ? '' : '[]'));
        }
        --$this->depth;
        $this->line('}');
        $type = Checker::resolved($body->type);
        return $e->op === 'sort' ? "\\AiLang\\ai_sort($out, '$type')" : $out;
    }

    private function binary(Expr $e, string $x, string $y): string
    {
        $op = $e->data;
        $type = Checker::resolved($e->args[0]->type);
        if ($op === '++') return $type === 'S' ? "($x . $y)" : "\\array_merge($x, $y)";
        if ($op === '==' || $op === '!=') return "($x {$op}= $y)";
        if ($type === 'D') {
            return match ($op) {
                '+' => "\\AiLang\\decimalAdd($x, $y)",
                '-' => "\\AiLang\\decimalAdd($x, \\AiLang\\decimalNegate($y))",
                '*' => "\\AiLang\\decimalMultiply($x, $y)",
                default => "(\\AiLang\\keyCompare('D', $x, $y) $op 0)",
            };
        }
        return match ($op) {
            '+' => "\\AiLang\\add($x, $y)",
            '-' => "\\AiLang\\subtract($x, $y)",
            '*' => "\\AiLang\\multiply($x, $y)",
            default => "(\\AiLang\\compare($x, $y) $op 0)",
        };
    }

    private function call(Expr $e, array $args): string
    {
        $name = $e->data;
        if (isset($this->ports[$name])) return $this->ports[$name].'('.implode(', ', $args).')';
        if (isset($this->symbols->names[$name])) {
            foreach ($this->symbols->functions[$name]['effects'] as $port) $args[] = $this->ports[$port];
            return '\\'.$this->symbols->names[$name].'('.implode(', ', $args).')';
        }
        $x = $args[0] ?? null;
        $y = $args[1] ?? null;
        $type = $e->args ? Checker::resolved($e->args[0]->type) : null;
        $out = Checker::resolved($e->type);
        return match ($name) {
            'json' => '\\AiLang\\ai_json('.var_export($type, true).", $x)",
            'decimal' => "((string) $x . '.0')",
            'div' => $type === 'D' ? "\\AiLang\\decimalDivide($x, $y)" : "\\AiLang\\ai_div($x, $y)",
            'keys' => "\\array_map('strval', \\array_keys($x))",
            'vals' => "\\array_values($x)",
            'has' => $type[0] === 'dict' ? "\\array_key_exists($y, $x)" : "\\in_array($y, $x, true)",
            'set' => '\\AiLang\\ai_set(['.implode(', ', $args)."], '$out[1]')",
            'incl' => "\\AiLang\\ai_set(\\array_merge($x, [$y]), '$out[1]')",
            'members' => $x,
            'reverse' => "\\array_reverse($x)",
            'str' => "((string) $x)",
            'len' => $type === 'S' ? "\\preg_match_all('/./us', $x)" : "\\count($x)",
            'join' => "\\implode($y, $x)",
            default => "\\AiLang\\ai_$name(".implode(', ', $args).')',
        };
    }

    private function ordered(Expr $e): bool
    {
        if ($e->op === 'unwrap' || ($e->op === 'call' && str_contains($e->data, '::'))) return true;
        foreach ($e->args as $child) if ($this->ordered($child)) return true;
        return false;
    }

    private function expr(Expr $e, array $env): string
    {
        $a = $e->args;
        $d = $e->data;
        switch ($e->op) {
            case 'I': return (string)(int)$d === $d ? $d : var_export($d, true);
            case 'D':
                $number = rtrim($d, '0');
                return var_export(str_ends_with($number, '.') ? $number.'0' : $number, true);
            case 'S': case 'B': return var_export($d, true);
            case 'var': return $env[$d];
            case 'block': case 'match':
                $out = $this->variable('value');
                $this->write($e, $env, $out);
                return $out;
            case 'map': case 'keep': case 'fold': case 'sort': return $this->loop($e, $env);
            case 'unwrap':
                $value = $this->stable($a[0], $env);
                $tag = Checker::resolved($a[0]->type)[0] === '?' ? 'some' : 'ok';
                $this->line("if (!isset({$value}['$tag'])) return $value;");
                return "{$value}['$tag']";
            case 'binary':
                if ($d === '&&' || $d === '||') {
                    $out = $this->save($this->expr($a[0], $env), 'condition');
                    $this->line('if ('.($d === '||' ? '!' : '').$out.') {');
                    ++$this->depth;
                    $this->write($a[1], $env, $out);
                    --$this->depth;
                    $this->line('}');
                    return $out;
                }
        }
        // PHP does not specify general operand order. Preserve calls before later effects.
        $prior = count($a) > 1 ? array_filter($a, $this->ordered(...)) : [];
        array_pop($prior);
        $args = [];
        foreach ($a as $i => $child) {
            $args[] = isset($prior[$i]) ? $this->stable($child, $env) : $this->expr($child, $env);
        }
        switch ($e->op) {
            case 'call': return $this->call($e, $args);
            case 'binary': return $this->binary($e, ...$args);
            case 'unary':
                if ($d === '!') return "(!$args[0])";
                return Checker::resolved($e->type) === 'D'
                    ? "\\AiLang\\decimalNegate($args[0])" : "\\AiLang\\negate($args[0])";
            case 'list': return '['.implode(', ', $args).']';
            case 'dict':
                $items = [];
                for ($i = 0; $i < count($args); $i += 2) $items[] = $args[$i].' => '.$args[$i+1];
                return '\\AiLang\\ai_dict(['.implode(', ', $items).'])';
            case 'record': case 'update':
                $keys = $e->op === 'record' ? $d[1] : $d;
                if ($e->op === 'update') $original = array_shift($args);
                $items = [];
                foreach ($keys as $i => $k) $items[] = "'$k' => $args[$i]";
                $fields = '['.implode(', ', $items).']';
                return isset($original) ? "\\array_replace($original, $fields)" : $fields;
            case 'tag': return "['$d' => ".($args[0] ?? 'null').']';
            case 'field': return $args[0]."['$d']";
            case 'parse': return '\\AiLang\\ai_parse('.var_export($d, true).", $args[0])";
        }
        throw new \LogicException("unknown expression $e->op");
    }

    /** Test data lives separately from the executable code used by HTTP. */
    public function tests(array $tests): string
    {
        $rows = [];
        foreach ($tests as $samples) {
            $steps = [];
            foreach ($samples as [$call,$expected]) {
                $args = array_map(fn($x) => $this->expr($x, []), $call->args);
                $steps[] = "'$call->data', [".implode(', ', $args).'], '.$this->expr($expected, []);
            }
            $first = array_shift($steps);
            $rest = array_map(fn($s) => "[$s]", $steps);
            $main = $samples[0][0];
            $signature = [array_map(fn($arg) => Checker::resolved($arg->type), $main->args), Checker::resolved($main->type)];
            $rows[] = "[$first, [".implode(', ', $rest).'], '.$main->line.', '.var_export($signature, true).']';
        }
        return "<?php\nreturn [\n".implode(",\n", $rows)."\n];\n";
    }
}
