<?php
declare(strict_types=1);
namespace AiLang\Build;

use RuntimeException;

final class Hole
{
    public mixed $target = null;
}

/** Global declarations are available before checking bodies, including across cycles. */
final class Symbols
{
    public array $records = [], $unions = [], $functions = [], $tags = [], $names = [];

    public function __construct(array $interfaces)
    {
        $reserved = explode(' ', 'abstract and array as break callable case catch class clone const continue declare default die do echo else elseif empty enddeclare endfor endforeach endif endswitch endwhile enum eval exit extends final finally fn for foreach function global goto if implements include include_once instanceof insteadof interface isset list match namespace new or print private protected public readonly require require_once return static switch throw trait try unset use var while xor yield true false null');
        $used = $templates = $instances = [];
        foreach ($interfaces as $module => $api) {
            $templates += $api['templates'];
            $instances += $api['instances'];
            $this->records += $api['records'];
            $this->unions += $api['unions'];
            $this->functions += $api['functions'];
            foreach ($api['unions'] as $type => $members) {
                foreach ($members as $tag => $_) $this->tags[$tag] = $type;
            }
            foreach ($api['functions'] as $key => $fn) {
                if ($fn['port']) continue;
                [, $local] = explode('::', $key);
                if (in_array(strtolower($local), $reserved, true)) $local .= '_';
                $base = "AiLang\\$module\\$local";
                $name = $base;
                for ($i = 2; isset($used[strtolower($name)]); ++$i) $name = $base.'_'.$i;
                $used[strtolower($name)] = true;
                $this->names[$key] = $name;
            }
        }
        foreach ($instances as $key => [$base, $args, $tags]) {
            if (!isset($templates[$base])) throw new RuntimeException("$key: expected a type template");
            [$params, $fields, $union] = $templates[$base];
            if (count($params) !== count($args)) throw new RuntimeException("$key: wrong number of type arguments");
            $bindings = array_combine($params, $args);
            if (count($tags) !== ($union ? count($fields) : 0)) throw new RuntimeException("$key: invalid variants");
            $members = array_map(fn($type) => self::replace($type, $bindings), $fields);
            if ($union) {
                $this->unions[$key] = array_combine($tags, $members);
                foreach ($tags as $tag) $this->tags[$tag] = $key;
            } else {
                $this->records[$key] = $members;
            }
        }
        foreach ($templates as $key => [$params, $fields]) {
            foreach ($fields as $t) if ($t !== null) $this->validate(self::replace($t, array_fill_keys($params, 'I')), $key);
        }
        foreach ($instances as $key => [, $args]) {
            foreach ($args as $type) $this->validate($type, $key);
        }
        foreach ($this->records + $this->unions as $key => $fields) {
            foreach ($fields as $type) if ($type !== null) $this->validate($type, $key);
        }
        foreach ($this->functions as $key => $fn) {
            foreach ($fn['params'] as $type) $this->validate($type, $key, $fn['generics']);
            $this->validate($fn['result'], $key, $fn['generics']);
            foreach ($fn['effects'] as $port) {
                if (empty($this->functions[$port]['port'])) throw new RuntimeException("$key: unknown port $port");
            }
        }
    }

    public static function replace($type, array $bindings)
    {
        if ($type === null) return null;
        if (!is_array($type)) return $bindings[$type] ?? $type;
        return array_map(fn($child) => self::replace($child, $bindings), $type);
    }

    public function validate($t, string $owner, array $generics = []): void
    {
        if (is_array($t)) {
            if ($t[0] === 'set' && !in_array($t[1], Checker::ORDERED, true)) {
                throw new RuntimeException("$owner: invalid set element type");
            }
            foreach (array_slice($t, 1) as $child) $this->validate($child, $owner, $generics);
        } elseif (!in_array($t, $generics, true) && !in_array($t, ['I','S','D','B'], true)
                  && !isset($this->records[$t]) && !isset($this->unions[$t])) {
            throw new RuntimeException("$owner: unknown type $t");
        }
    }

    public function check(array $module): array
    {
        $calls = [];
        foreach ($module['bodies'] as $name => $expr) {
            $fn = $this->functions[$name];
            $checker = new Checker($this, $name, $fn['result']);
            $checker->expect($expr, $fn['params'], $fn['result']);
            $checker->finish();
            $calls[$name] = array_keys($checker->calls);
        }
        foreach ($module['tests'] as $samples) {
            $owner = $samples[0][0]->data;
            $checker = new Checker($this, $owner, null);
            foreach ($samples as $i => [$call, $value]) {
                if (($this->functions[$call->data]['port'] ?? null) !== ($i !== 0)) {
                    throw new RuntimeException("$owner:$call->line: invalid test or replay target $call->data");
                }
                foreach ([...$call->args, $value] as $v) $checker->closed($v);
                $checker->expect($value, [], $checker->infer($call, []));
            }
            $checker->finish();
        }
        return $calls;
    }

    /** Recheck the least fixed point even for cached callers of a changed body. */
    public function effects(array $calls): void
    {
        $actual = [];
        foreach ($this->functions as $key => $fn) $actual[$key] = $fn['port'] ? [$key => true] : [];
        do {
            $changed = false;
            foreach ($calls as $key => $targets) {
                $n = count($actual[$key]);
                foreach ($targets as $target) $actual[$key] += $actual[$target];
                if (count($actual[$key]) !== $n) $changed = true;
            }
        } while ($changed);
        foreach ($calls as $key => $_) {
            $ports = array_keys($actual[$key]);
            sort($ports, SORT_STRING);
            if ($ports !== $this->functions[$key]['effects']) {
                throw new RuntimeException("$key: required effects: ".implode(', ', $ports));
            }
        }
    }
}

final class Checker
{
    public const ORDERED = ['I','D','S'];
    private array $holes = [], $constraints = [], $fields = [], $serialized = [];
    public array $calls = [];

    public function __construct(private Symbols $symbols, private string $owner, private mixed $result) {}

    private function fail(Expr $e, string $message): never
    {
        throw new RuntimeException("{$this->owner}:$e->line: $message");
    }

    private function fresh(Expr $e): Hole
    {
        $h = new Hole();
        $this->holes[] = [$h, $e];
        return $h;
    }

    private static function root($t)
    {
        if ($t instanceof Hole && $t->target !== null) return $t->target = self::root($t->target);
        return $t;
    }

    public static function resolved($t)
    {
        $t = self::root($t);
        return is_array($t) ? array_map(self::resolved(...), $t) : $t;
    }

    private function occurs(Hole $v, $t): bool
    {
        $t = self::root($t);
        if (is_array($t)) foreach (array_slice($t, 1) as $child) {
            if ($this->occurs($v, $child)) return true;
        }
        return $v === $t;
    }

    private function unify(Expr $e, $a, $b): void
    {
        $a = self::root($a);
        $b = self::root($b);
        if ($a === $b) return;
        if ($b instanceof Hole) [$a,$b] = [$b,$a];
        if ($a instanceof Hole) {
            if ($this->occurs($a, $b)) $this->fail($e, 'infinite type');
            $a->target = $b;
        } elseif (is_array($a) && is_array($b) && $a[0] === $b[0]) {
            for ($i = 1; $i < count($a); ++$i) $this->unify($e, $a[$i], $b[$i]);
        } else {
            $this->fail($e, 'incompatible types '.json_encode([$a,$b]));
        }
    }

    public function finish(): void
    {
        while ($this->fields) {
            $pending = $this->fields;
            $this->fields = [];
            foreach ($pending as $entry) {
                [$e,$receiver,$key,$out] = $entry;
                $t = self::root($receiver);
                if ($t instanceof Hole) {
                    $this->fields[] = $entry;
                } elseif ($key === null) {
                    if (!is_array($t) || !in_array($t[0], ['list','dict','set'], true)) $this->fail($e, 'expected collection');
                    $this->unify($e, $out, $t[0] === 'dict' ? 'S' : $t[1]);
                } else {
                    if (!is_string($t) || !isset($this->symbols->records[$t][$key])) $this->fail($e, "unknown field $key");
                    $this->unify($e, $out, $this->symbols->records[$t][$key]);
                }
            }
            if (count($pending) === count($this->fields)) $this->fail($pending[0][0], 'undetermined receiver type');
        }
        foreach ($this->holes as [$h,$e]) if (self::root($h) instanceof Hole) $this->fail($e, 'undetermined type');
        foreach ($this->serialized as $arg) $this->symbols->validate(self::resolved($arg->type), $this->owner);
        foreach ($this->constraints as [$e,$t,$allowed]) {
            $t = self::root($t);
            if (!in_array(is_array($t) ? $t[0] : $t, $allowed, true)) {
                $this->fail($e, 'expected '.implode(' or ', $allowed));
            }
        }
    }

    public function closed(Expr $e): void
    {
        if ($e->op === 'unary' && $e->data === '-' && in_array($e->args[0]->op, ['I','D'], true)) return;
        if (!in_array($e->op, ['S','I','D','B','list','dict','tag','record'], true)
            && !($e->op === 'call' && $e->data === 'set')) $this->fail($e, 'expected closed test data');
        foreach ($e->args as $child) $this->closed($child);
    }

    public function expect(Expr $e, array $env, $type): void
    {
        $this->unify($e, $this->infer($e, $env), $type);
    }

    private function arguments(Expr $e, array $env, array $types): void
    {
        if (count($types) !== count($e->args)) $this->fail($e, 'expected '.count($types).' arguments');
        foreach (array_values($types) as $i => $t) $this->expect($e->args[$i], $env, $t);
    }

    private function bind(Expr $e, array &$env, string $name, $type): void
    {
        if (isset($env[$name])) $this->fail($e, "shadowing $name");
        $env[$name] = $type;
    }

    private function variant(Expr $e, string $name): array
    {
        if ($name === 'some' || $name === 'none') {
            $v = $this->fresh($e);
            return [['?', $v], ['some'=>$v,'none'=>null]];
        }
        if ($name === 'ok' || $name === 'err') {
            $v = $this->fresh($e);
            $err = $this->fresh($e);
            return [['!', $v, $err], ['ok'=>$v,'err'=>$err]];
        }
        $type = $this->symbols->tags[$name] ?? $this->fail($e, "unknown variant $name");
        return [$type, $this->symbols->unions[$type]];
    }

    private function call(Expr $e, array $env)
    {
        $name = $e->data;
        if (isset($this->symbols->functions[$name])) {
            $fn = $this->symbols->functions[$name];
            $this->calls[$name] = true;
            if ($fn['generics']) {
                $bindings = [];
                foreach ($fn['generics'] as $key) $bindings[$key] = $this->fresh($e);
                $this->arguments($e, $env, Symbols::replace($fn['params'], $bindings));
                return Symbols::replace($fn['result'], $bindings);
            }
            $this->arguments($e, $env, $fn['params']);
            return $fn['result'];
        }
        $t = $this->fresh($e);
        $seq = ['list',$t];
        $dict = ['dict',$t];
        $set = ['set',$t];
        $allowed = match ($name) {
            'len' => ['list','S','dict','set'], 'slice' => ['list','S'],
            'str','div' => ['I','D'], 'set','incl','excl','members' => self::ORDERED,
            default => null,
        };
        if ($allowed) $this->constraints[] = [$e,$t,$allowed];
        if ($name === 'has') {
            $item = $this->fresh($e);
            $this->fields[] = [$e,$t,null,$item];
        }
        [$inputs,$out] = match ($name) {
            'has' => [[$t,$item],'B'], 'len' => [[$t],'I'], 'slice' => [[$t,'I','I'],$t],
            'str','json' => [[$t],'S'], 'div' => [[$t,$t],['?',$t]],
            'lookup' => [[$dict,'S'],['?',$t]], 'put' => [[$dict,'S',$t],$dict],
            'omit' => [[$dict,'S'],$dict], 'keys' => [[$dict],['list','S']], 'vals' => [[$dict],$seq],
            'set' => [array_fill(0, count($e->args), $t),$set], 'incl','excl' => [[$set,$t],$set],
            'members' => [[$set],$seq], 'reverse' => [[$seq],$seq],
            'at' => [[$seq,'I'],['?',$t]], 'replace' => [[$seq,'I',$t],['?',$seq]],
            'removeAt' => [[$seq,'I'],['?',$seq]],
            'range' => [[$t],['list','I']], 'decimal' => [[$t],'D'],
            'join' => [[['list',$t],'S'],'S'], 'mod' => [[$t,'I'],['?','I']],
            default => $this->fail($e, "unknown function $name"),
        };
        if (in_array($name, ['range','decimal','mod','join'], true)) $this->unify($e, $t, $name === 'join' ? 'S' : 'I');
        $this->arguments($e, $env, $inputs);
        if ($name === 'json') $this->serialized[] = $e->args[0];
        return $out;
    }

    public function infer(Expr $e, array $env)
    {
        return $e->type = $this->expression($e, $env);
    }

    private function expression(Expr $e, array $env)
    {
        $d = $e->data;
        $a = $e->args;
        switch ($e->op) {
            case 'I': case 'D': case 'S': case 'B': return $e->op;
            case 'var': return $env[$d] ?? $this->fail($e, "unknown variable $d");
            case 'list': case 'dict':
                $t = $this->fresh($e);
                foreach ($a as $i => $x) $this->expect($x, $env, $e->op === 'dict' && $i%2 === 0 ? 'S' : $t);
                return [$e->op,$t];
            case 'parse':
                $this->symbols->validate($d, $this->owner);
                $this->expect($a[0], $env, 'S');
                return ['?',$d];
            case 'tag':
                [$type,$tags] = $this->variant($e, $d);
                $this->arguments($e, $env, $tags[$d] === null ? [] : [$tags[$d]]);
                return $type;
            case 'record':
                [$type,$keys] = $d;
                $fields = $this->symbols->records[$type] ?? null;
                if (!$fields || array_keys($fields) !== $keys) $this->fail($e, "invalid record or field order $type");
                $this->arguments($e, $env, $fields);
                return $type;
            case 'field':
                $t = $this->fresh($e);
                $this->fields[] = [$e,$this->infer($a[0], $env),$d,$t];
                return $t;
            case 'update':
                $t = $this->infer($a[0], $env);
                foreach ($d as $i => $key) $this->fields[] = [$e,$t,$key,$this->infer($a[$i+1], $env)];
                return $t;
            case 'call': return $this->call($e, $env);
            case 'unwrap':
                if (!is_array($this->result) || !in_array($this->result[0], ['?','!'], true)) {
                    $this->fail($e, 'invalid ? return type');
                }
                $expected = $this->result;
                $expected[1] = $this->fresh($e);
                $this->expect($a[0], $env, $expected);
                return $expected[1];
            case 'unary':
                $t = $this->infer($a[0], $env);
                $this->constraints[] = [$e,$t,$d === '!' ? ['B'] : ['I','D']];
                return $t;
            case 'binary':
                $t = $this->infer($a[0], $env);
                $this->expect($a[1], $env, $t);
                if ($d === '&&' || $d === '||') $this->unify($e, $t, 'B');
                elseif ($d === '++') $this->constraints[] = [$e,$t,['S','list']];
                elseif ($d !== '==' && $d !== '!=') $this->constraints[] = [$e,$t,['I','D']];
                return in_array($d, ['+','-','*','++'], true) ? $t : 'B';
            case 'block':
                $out = $this->fresh($e);
                $last = array_pop($a);
                foreach ($a as $step) {
                    if ($step->op === 'bind') {
                        $this->bind($step, $env, $step->data, $this->infer($step->args[0], $env));
                    } else {
                        $this->expect($step->args[0], $env, 'B');
                        $this->expect($step->args[1], $env, $out);
                    }
                }
                $this->expect($last, $env, $out);
                return $out;
            case 'match':
                [$type,$tags] = $this->variant($e, $d[0][0]);
                $this->expect($a[0], $env, $type);
                $out = $this->fresh($e);
                foreach ($d as $i => [$tag,$binder]) {
                    if (!array_key_exists($tag, $tags) || ($tags[$tag] === null) !== ($binder === null)) {
                        $this->fail($e, "invalid case arm $tag");
                    }
                    $scope = $env;
                    if ($binder !== null) $this->bind($e, $scope, $binder, $tags[$tag]);
                    $this->expect($a[$i+1], $scope, $out);
                    unset($tags[$tag]);
                }
                if ($tags) $this->fail($e, 'incomplete case');
                return $out;
            case 'map': case 'keep': case 'sort': case 'fold':
                $elem = $this->fresh($e);
                $this->expect($a[0], $env, ['list',$elem]);
                if ($e->op === 'fold') {
                    $acc = $this->infer($a[1], $env);
                    $this->bind($e, $env, $d[0], $acc);
                }
                $this->bind($e, $env, end($d), $elem);
                $body = $this->infer(end($a), $env);
                if ($e->op === 'map') return ['list',$body];
                if ($e->op === 'sort') $this->constraints[] = [$e,$body,self::ORDERED];
                else $this->unify($e, $body, $acc ?? 'B');
                return $acc ?? ['list',$elem];
        }
        $this->fail($e, 'unexpected expression');
    }
}
