<?php
declare(strict_types=1);
// Equivalent small-integer workloads for tools.compare.
function increment(int $i): int { return $i + 1; }
function fib(int $n): int { return $n < 2 ? $n : fib($n - 1) + fib($n - 2); }
function run(string $name, int $n): int {
    switch ($name) {
        case "total":
            $s = 0;
            for ($i = 0; $i < $n; $i++) $s += $i;
            return $s;
        case "pipeline":
            $xs = [];
            for ($i = 0; $i < $n; $i++) $xs[] = $i * 2;
            return array_sum(array_filter($xs, fn($x) => $x > $n));
        case "calls":
            $s = 0;
            for ($i = 0; $i < $n; $i++) $s += increment($i);
            return $s;
        case "fib": return fib($n);
        default: throw new InvalidArgumentException($name);
    }
}
$args = json_decode($argv[2], true, flags: JSON_THROW_ON_ERROR);
if (count($args) === 1) {
    $result = run($argv[1], $args[0]);
} else {
    $result = [];
    for ($i = 0; $i < $args[1]; $i++) $result[] = run($argv[1], $args[0]);
}
echo json_encode($result), "\n";
