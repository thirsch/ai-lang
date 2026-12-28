<?php
declare(strict_types=1);
namespace AiLang;

use RuntimeException;

// Generated programs use native 64-bit ints, then canonical decimal strings
// beyond the machine range. Never use a rounded float as an integer result.
if (PHP_INT_SIZE !== 8) throw new RuntimeException('64-bit PHP required');

function integer(string $digits): int|string {
    $i = (int)$digits;
    return (string)$i === $digits ? $i : $digits;
}

function compare($x, $y): int {
    if (is_int($x) && is_int($y)) return $x <=> $y;
    $a = (string)$x;
    $b = (string)$y;
    $neg = $a[0] === '-';
    if ($neg !== ($b[0] === '-')) return $neg ? -1 : 1;
    $cmp = (strlen($a) <=> strlen($b)) ?: strcmp($a, $b);
    return $neg ? -$cmp : $cmp;
}

function negate($x) {
    if (is_int($x) && $x !== PHP_INT_MIN) return -$x;
    $a = (string)$x;
    return integer($a[0] === '-' ? substr($a, 1) : '-'.$a);
}

function add($x, $y) {
    if (is_int($x) && is_int($y) && is_int($sum = $x + $y)) return $sum;
    $a = ltrim((string)$x, '-');
    $b = ltrim((string)$y, '-');
    $neg = compare($x, 0) < 0;
    $sign = $neg === (compare($y, 0) < 0) ? 1 : -1;
    if (compare($a, $b) < 0) {
        [$a, $b] = [$b, $a];
        if ($sign === -1) $neg = !$neg;
    }
    $digits = '';
    $carry = 0;
    for ($i = strlen($a)-1, $j = strlen($b)-1; $i >= 0; --$i, --$j) {
        $v = (int)$a[$i] + ($j < 0 ? 0 : $sign * (int)$b[$j]) + $carry;
        $carry = $v < 0 ? -1 : intdiv($v, 10);
        $digits .= (string)($v - 10 * $carry);
    }
    $digits = ltrim(($carry ? '1' : '').strrev($digits), '0');
    return $digits === '' ? 0 : integer(($neg ? '-' : '').$digits);
}

function subtract($x, $y) { return add($x, negate($y)); }

function multiply($x, $y) {
    if (is_int($x) && is_int($y) && is_int($prod = $x * $y)) return $prod;
    $a = strrev(ltrim((string)$x, '-'));
    $b = strrev(ltrim((string)$y, '-'));
    $digits = array_fill(0, strlen($a) + strlen($b), 0);
    for ($i = 0; $i < strlen($a); ++$i) {
        $carry = 0;
        for ($j = 0; $j < strlen($b); ++$j) {
            $v = (int)$a[$i] * (int)$b[$j] + $digits[$i+$j] + $carry;
            $digits[$i+$j] = $v % 10;
            $carry = intdiv($v, 10);
        }
        $digits[$i+$j] = $carry;
    }
    $s = ltrim(strrev(implode('', $digits)), '0');
    $neg = (compare($x, 0) < 0) !== (compare($y, 0) < 0);
    return $s === '' ? 0 : integer(($neg ? '-' : '').$s);
}

function quotient($x, $y, bool $remainder): array {
    if ($y === 0) return ['none' => null];
    if (is_int($x) && is_int($y) && !($x === PHP_INT_MIN && $y === -1)) {
        return ['some' => $remainder ? $x % $y : intdiv($x, $y)];
    }
    $b = integer(ltrim((string)$y, '-'));
    $r = 0;
    $q = '';
    foreach (str_split(ltrim((string)$x, '-')) as $digit) {
        $r = integer(($r === 0 ? '' : (string)$r).$digit);
        $n = 0;
        while (compare($r, $b) >= 0) {
            $r = subtract($r, $b);
            ++$n;
        }
        $q .= (string)$n;
    }
    $q = integer(ltrim($q, '0') ?: '0');
    $negative = compare($x, 0) < 0;
    if ($remainder) return ['some' => $negative ? negate($r) : $r];
    return ['some' => $negative !== (compare($y, 0) < 0) ? negate($q) : $q];
}

function ai_div($x, $y) { return quotient($x, $y, false); }
function ai_mod($x, $y) { return quotient($x, $y, true); }
function ai_at($xs, $i) { return isset($xs[$i]) ? ['some' => $xs[$i]] : ['none' => null]; }
function ai_range($n) {
    if (compare($n, 0) <= 0) return [];
    if (!is_int($n)) throw new RuntimeException('range exceeds address space');
    return range(0, $n - 1);
}

function decimalUnits(string $value): int|string {
    if (!preg_match('/^(-?)(0|[1-9][0-9]*)\.([0-9]{1,6})$/D', $value, $parts)) {
        throw new RuntimeException('invalid decimal');
    }
    $digits = ltrim($parts[2].str_pad($parts[3], 6, '0'), '0');
    return $digits === '' ? 0 : integer($parts[1].$digits);
}

function decimalText($units): string {
    $units = (string)$units;
    $digits = str_pad(ltrim($units, '-'), 7, '0', STR_PAD_LEFT);
    $fraction = rtrim(substr($digits, -6), '0') ?: '0';
    return ($units[0] === '-' ? '-' : '').substr($digits, 0, -6).'.'.$fraction;
}

function decimalAdd($x, $y) {
    return decimalText(add(decimalUnits($x), decimalUnits($y)));
}

function decimalNegate($x) {
    return decimalText(negate(decimalUnits($x)));
}

function decimalMultiply($x, $y) {
    $product = multiply(decimalUnits($x), decimalUnits($y));
    return decimalText(quotient($product, 1000000, false)['some']);
}

function decimalDivide($x, $y) {
    $ratio = quotient(multiply(decimalUnits($x), 1000000), decimalUnits($y), false);
    return isset($ratio['some']) ? ['some' => decimalText($ratio['some'])] : $ratio;
}

function keyCompare($type, $x, $y): int {
    return match ($type) {
        'S' => strcmp($x, $y),
        'D' => compare(decimalUnits($x), decimalUnits($y)),
        'I' => compare($x, $y),
    };
}

function ai_sort(array $pairs, string $type): array {
    usort($pairs, fn($a, $b) => keyCompare($type, $a[0], $b[0]));
    return array_column($pairs, 1);
}

function ai_set(array $xs, string $type): array {
    usort($xs, fn($x, $y) => keyCompare($type, $x, $y));
    $result = [];
    foreach ($xs as $x) {
        if (!$result || $result[count($result)-1] !== $x) $result[] = $x;
    }
    return $result;
}

function ai_excl(array $xs, $x): array {
    return array_values(array_filter($xs, fn($item) => $item !== $x));
}

function ai_dict(array $items): array {
    ksort($items, SORT_STRING);
    return $items;
}

function ai_lookup(array $items, string $key): array {
    return array_key_exists($key, $items) ? ['some' => $items[$key]] : ['none' => null];
}

function ai_put(array $items, string $key, $value): array {
    $items[$key] = $value;
    return ai_dict($items);
}

function ai_omit(array $items, string $key): array {
    unset($items[$key]);
    return $items;
}

function ai_slice($items, $start, $length) {
    $start = max(0, (int)$start);
    $length = max(0, (int)$length);
    if (is_array($items)) return array_slice($items, $start, $length);
    $chars = preg_split('//u', $items, -1, PREG_SPLIT_NO_EMPTY);
    return implode('', array_slice($chars, $start, $length));
}

function ai_replace(array $xs, $index, $value): array {
    if (!isset($xs[$index])) return ['none' => null];
    $xs[$index] = $value;
    return ['some' => $xs];
}

function ai_removeAt(array $xs, $index): array {
    if (!isset($xs[$index])) return ['none' => null];
    array_splice($xs, $index, 1);
    return ['some' => $xs];
}

function decode($t, $v, bool $json = false) {
    if ($t === 'I') {
        if (is_int($v)) return $v;
        if (is_string($v) && preg_match('/^(0|-?[1-9][0-9]*)$/D', $v)) return integer($v);
    } elseif ($t === 'D' && is_string($v)) {
        return decimalText(decimalUnits($v));
    } elseif ($t === 'S' && is_string($v) && preg_match('//u', $v)) {
        return $v;
    } elseif ($t === 'B' && is_bool($v)) {
        return $v;
    } elseif (is_array($t) && in_array($t[0], ['list','set'], true)) {
        if (is_array($v) && array_is_list($v)) {
            $items = array_map(fn($x) => decode($t[1], $x, $json), $v);
            return $t[0] === 'set' ? ai_set($items, $t[1]) : $items;
        }
    } elseif (is_array($t) && $t[0] === 'dict') {
        if ($v instanceof \stdClass || (!$json && is_array($v))) {
            return ai_dict(array_map(fn($x) => decode($t[1], $x, $json), (array)$v));
        }
    } elseif (is_array($v) || $v instanceof \stdClass) {
        $v = (array)$v;
        if (is_string($t) && isset(RECORDS[$t])) {
            $fields = RECORDS[$t];
            if (count($fields) === count($v) && !array_diff_key($fields, $v)) {
                $result = [];
                foreach ($fields as $key => $type) $result[$key] = decode($type, $v[$key], $json);
                return $result;
            }
        } elseif (count($v) === 1) {
            $members = is_string($t) ? (UNIONS[$t] ?? []) :
                ($t[0] === '?' ? ['some' => $t[1], 'none' => null] : ['ok' => $t[1], 'err' => $t[2]]);
            $tag = array_key_first($v);
            if (array_key_exists($tag, $members)) {
                if ($members[$tag] !== null) return [$tag => decode($members[$tag], $v[$tag], $json)];
                if ($v[$tag] === null) return $v;
            }
        }
    }
    throw new RuntimeException('invalid value for '.json_encode($t));
}

function wire($type, $value) {
    if (!is_array($value)) return $value;
    if (is_array($type)) {
        if ($type[0] === 'dict') {
            return (object)array_map(fn($v) => wire($type[1], $v), $value);
        }
        if ($type[0] === 'list' || $type[0] === 'set') {
            return array_map(fn($v) => wire($type[1], $v), $value);
        }
        $key = array_key_first($value);
        return [$key => wire($key === 'err' ? $type[2] : $type[1], $value[$key])];
    }
    $fields = RECORDS[$type] ?? UNIONS[$type];
    foreach ($value as $key => $v) $value[$key] = wire($fields[$key], $v);
    return $value;
}

function ai_json($type, $value): string {
    return json_encode(wire($type, $value),
        JSON_UNESCAPED_UNICODE | JSON_UNESCAPED_SLASHES | JSON_UNESCAPED_LINE_TERMINATORS | JSON_THROW_ON_ERROR);
}

function ai_parse($type, string $text): array {
    try {
        $decoded = json_decode($text, false, 512, JSON_THROW_ON_ERROR);
        return ['some' => decode($type, $decoded, true)];
    } catch (\JsonException | RuntimeException $error) {
        return ['none' => null];
    }
}

// @cli
function arguments(string $name, $args, ?array $types = null): array {
    $types ??= SIGNATURES[$name][0] ?? throw new RuntimeException("$name: expected a concrete entry point");
    if (!is_array($args) || !array_is_list($args) || count($types) !== count($args)) {
        throw new RuntimeException("$name: expected an array of ".count($types).' arguments');
    }
    return array_map(__NAMESPACE__.'\\decode', $types, $args);
}

function invoke(string $name, $args, callable $port, ?array $testTypes = null) {
    if (!isset(FUNCTIONS[$name])) throw new RuntimeException("unknown function $name");
    $args = arguments($name, $args, $testTypes);
    foreach (EFFECTS[$name] ?? [] as $key) {
        $args[] = fn(...$values) => $port($key, $values);
    }
    return FUNCTIONS[$name](...$args);
}

function run(string $name, array $args = [], array $ports = []) {
    return invoke($name, $args, function ($key, $values) use ($ports) {
        if (!isset($ports[$key])) throw new RuntimeException("missing port $key");
        return decode(SIGNATURES[$key][1], $ports[$key](...$values));
    });
}

function replay(string $name, $args, $steps, ?array $testTypes = null) {
    if (!is_array($steps) || !array_is_list($steps)) throw new RuntimeException('invalid replay');
    $at = 0;
    $result = invoke($name, $args, function ($key, $values) use (&$at, $steps) {
        $step = $steps[$at++] ?? null;
        if (!is_array($step) || !array_is_list($step) || count($step) !== 3 ||
            $step[0] !== $key || arguments($key, $step[1]) !== $values) {
            throw new RuntimeException("unexpected port call $key");
        }
        return decode(SIGNATURES[$key][1], $step[2]);
    }, $testTypes);
    if ($at !== count($steps)) throw new RuntimeException('unused replay step');
    return $result;
}

function main(array $argv): void {
    if (($argv[1] ?? '') === 'test' && count($argv) === 2) {
        foreach (TESTS as [$name, $args, $expected, $steps, $line, $signature]) {
            try {
                $actual = replay($name, $args, $steps, $signature[0]);
                if ($actual !== $expected) {
                    throw new RuntimeException('expected '.json_encode($expected).', got '.json_encode($actual));
                }
            } catch (\Throwable $e) {
                throw new RuntimeException("$name:$line: ".$e->getMessage(), 0, $e);
            }
        }
        echo count(TESTS)." tests passed\n";
        return;
    }
    if (($argv[1] ?? '') !== 'run' || !isset($argv[2]) || count($argv) > 6) {
        throw new RuntimeException('usage: test | run module::function [args] [--replay steps]');
    }
    $rest = array_slice($argv, 3);
    $args = ($rest[0] ?? '--replay') === '--replay' ? '[]' : array_shift($rest);
    if ($rest && (count($rest) !== 2 || $rest[0] !== '--replay')) throw new RuntimeException('invalid flags');
    $result = replay($argv[2], json_decode($args, false, 512, JSON_THROW_ON_ERROR),
                     json_decode($rest[1] ?? '[]', false, 512, JSON_THROW_ON_ERROR));
    echo ai_json(SIGNATURES[$argv[2]][1], $result).PHP_EOL;
}
