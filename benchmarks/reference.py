"""Equivalent small-integer workloads for tools.compare."""
import json
import sys


def increment(i):
    return i + 1


def fib(n):
    return n if n < 2 else fib(n - 1) + fib(n - 2)


def run(name, n):
    if name == "total":
        return sum(range(n))
    if name == "pipeline":
        xs = [i * 2 for i in range(n)]
        return sum([x for x in xs if x > n])
    if name == "calls":
        result = 0
        for i in range(n):
            result += increment(i)
        return result
    if name == "fib":
        return fib(n)
    raise ValueError(name)


if __name__ == "__main__":
    name = sys.argv[1]
    n, *batch = json.loads(sys.argv[2])
    print(json.dumps([run(name, n) for _ in range(batch[0])] if batch else run(name, n)))
