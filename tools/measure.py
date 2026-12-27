"""Reproduce the README measurements from the repository root."""

from pathlib import Path
from statistics import median

import tiktoken

from ai import Project


def main():
    enc = tiktoken.get_encoding("o200k_base")

    def count(source):
        return len(enc.encode_ordinary(source))

    sources = [(p, p.read_text(encoding="utf-8"))
               for p in sorted(Path("examples").glob("*.ai"))]
    project = Project(sources)
    roots = sorted(k for k, decl in project.symbols.items() if decl.data == "function")
    print("primer", count(Path("CORE.txt").read_text(encoding="utf-8")))
    print("sources", count("".join(s for _, s in sources)))
    print("all compact", count(project.context(roots)))
    costs = []
    for key in roots:
        costs.append(count(project.context([key])))
        print(key, costs[-1])
    print("median", median(costs))


if __name__ == "__main__":
    main()
