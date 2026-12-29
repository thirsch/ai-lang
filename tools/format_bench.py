"""Compare complete ai-lang reply frames for identical, checked CLI results."""
import argparse
import json
from pathlib import Path
from statistics import median
import subprocess
import sys
from timeit import repeat

from agent_format import Responses, decode, frame
from agent_tools import cost_function
import toon


ROOT = Path(__file__).resolve().parents[1]


def fixtures(spec):
    """Run the upstream encoder vectors without adding a network dependency."""
    count = 0
    for path in sorted((spec / "tests/fixtures/encode").glob("*.json")):
        for case in json.loads(path.read_text(encoding="utf-8"))["tests"]:
            opts = case.get("options", {})
            text = toon.dumps(case["input"], delimiter=opts.get("delimiter", ","),
                              indent=opts.get("indentSize", 2))
            if text != case["expected"] or (not opts and toon.loads(text) != case["input"]):
                raise ValueError(f"{path}: {case['name']}")
            count += 1
    if not count:
        raise ValueError("no encoder fixtures found")
    print(f"{count} TOON encoder cases passed")


def benchmark(encoding, number):
    measure = cost_function(encoding)
    modes = ("json", "grouped", "toon")
    print(encoding, "bytes" if encoding == "utf8" else "tokens", "including final LF")
    print("case\tjson\tgrouped\ttoon\twinner\tmedian auto µs")
    for label, args in [
        ("lint", ["lint", "."]),
        ("impact", ["impact", "examples", "store::quote"]),
        ("test", ["test", "examples"]),
        ("ctx", ["ctx", "examples", "store::quote", "--encoding", encoding]),
    ]:
        reply = json.loads(subprocess.check_output([sys.executable, "ai.py", *args, "--json"], cwd=ROOT))
        for stream in (False, True):
            auto = Responses("auto", encoding, stream)
            frames = {mode: frame(reply, mode, stream) for mode in modes}
            if any(decode(text) != reply for text in frames.values()):
                raise ValueError(f"{label}: lossy encoding")
            costs = {mode: measure(text) for mode, text in frames.items()}
            winner = min(costs, key=costs.get)
            if auto.render(reply) != frames[winner]:
                raise ValueError(f"{label}: wrong selection")
            elapsed = median(repeat(lambda: auto.render(reply), number=number, repeat=5))
            print(label + ("/line" if stream else ""), *costs.values(), winner,
                  round(elapsed * 1e6 / number, 1), sep="\t")


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--encoding", choices=("utf8", "o200k_base"), default="utf8")
    cli.add_argument("--repeat", type=int, default=100)
    cli.add_argument("--spec", type=Path, help="local checkout of toon-format/spec v4.4.0")
    args = cli.parse_args()
    if args.repeat < 1:
        cli.error("--repeat must be positive")
    if args.spec:
        fixtures(args.spec)
    benchmark(args.encoding, args.repeat)
