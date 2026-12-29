"""Compiler-backed change selection, context packing and agent responses."""
from collections import defaultdict, deque
import hashlib
import json
from functools import cached_property


def digest(value):
    return hashlib.sha256(json.dumps(value, separators=(",", ":"), sort_keys=True).encode()).hexdigest()


def revision(project):
    # Stable across machines and standalone CLI extraction directories.
    return digest({str(module): text for module, (_, text) in project.sources.items()})


def require_targets(project, targets):
    if not isinstance(targets, list) or not targets or not all(isinstance(k, str) for k in targets):
        raise ValueError("expected a non-empty list of qualified symbols")
    for key in targets:
        if key not in project.symbols:
            raise ValueError(f"unknown symbol: {key}")
    return list(dict.fromkeys(targets))


class Analysis:
    def __init__(self, project, program):
        self.project = project
        self.program = program
        self.reverse = defaultdict(set)
        self.callers = defaultdict(set)
        self.calls = {}
        self.tests = defaultdict(list)
        aliases = defaultdict(set)
        for key, decl in project.symbols.items():
            aliases[id(decl)].add(key)
        for key, decl in project.symbols.items():
            module = key.split("::")[0]
            nodes = [decl, *project.examples.get(key, ())]
            # Variant and type names share one declaration. Follow type and
            # replay references too, even when the compiler inlines a call.
            dependencies = set(aliases[id(decl)])
            for node in nodes:
                dependencies.update(project.references(module, node))
            for dep in dependencies - {key}:
                self.reverse[dep].add(key)
            if decl.data == "function":
                self.calls[key] = program.calls[key]
                for dep in self.calls[key]:
                    self.callers[dep].add(key)
        for case in program.tests:
            call = case[0][0]
            self.tests[call.data].append(call.line)

    @cached_property
    def fingerprints(self):
        hashes = {}
        for key, decl in self.project.symbols.items():
            text = self.project.sources[key.split("::")[0]][1]
            nodes = [decl, *self.project.examples.get(key, ())]
            hashes[key] = digest([text[n.meta.start_pos:n.meta.end_pos] for n in nodes])
        return hashes

    def snapshot(self):
        return dict(format=1, symbols=self.fingerprints)

    def changes(self, snapshot):
        if not isinstance(snapshot, dict) or snapshot.get("format") != 1 or not isinstance(snapshot.get("symbols"), dict):
            raise ValueError("expected an ai snapshot (format 1)")
        old = snapshot["symbols"]
        if not all(isinstance(s, str) and len(s) == 64 and all(c in "0123456789abcdef" for c in s)
                   for s in old.values()):
            raise ValueError("invalid snapshot fingerprints")
        return sorted(k for k in old.keys() | self.fingerprints.keys() if old.get(k) != self.fingerprints.get(k))

    def impact(self, targets, snapshot=None):
        if snapshot is not None:
            if targets:
                raise ValueError("choose explicit symbols or --since")
            targets = self.changes(snapshot)
        else:
            targets = require_targets(self.project, targets)
        reached = set(targets)
        queue = deque(targets)
        while queue:
            for dep in self.reverse[queue.popleft()] - reached:
                reached.add(dep)
                queue.append(dep)
        # A removed declaration no longer has reverse edges in this graph.
        removed = reached - self.project.symbols.keys()
        if removed:
            reached.update(self.project.symbols)
        functions = sorted(reached & self.calls.keys())
        tests = {key: self.tests[key] for key in functions if self.tests.get(key)}
        return dict(targets=targets, removed=sorted(removed), functions=functions, tests=tests,
                    selected=sum(map(len, tests.values())), total=len(self.program.tests))

    def explain(self, targets):
        keys = require_targets(self.project, targets)
        symbols = {s["module"] + "::" + s["name"]: s for s in self.project.index()}
        result = {}
        for key in keys:
            s = symbols[key]
            fn = self.program.functions.get(key)
            result[key] = dict(kind=s["kind"], signature=s["signature"], file=s["file"], line=s["line"],
                               calls=sorted(self.calls.get(key, ())), callers=sorted(self.callers[key]),
                               effects=sorted(fn.effects) if fn else [], tests=self.tests[key],
                               referencedBy=sorted(self.reverse[key]))
        return dict(symbols=result)

    def lint(self):
        findings = []
        for key in sorted(self.calls):
            if not self.tests.get(key):
                findings.append(dict(kind="no-direct-example", symbol=key,
                                     line=self.program.functions[key].line))
        return dict(findings=findings)

    def context(self, targets, budget=None, encoding="utf8", expand=False):
        chosen = require_targets(self.project, targets)
        if budget is not None and (type(budget) is not int or budget < 1):
            raise ValueError("budget must be a positive integer")
        if encoding == "utf8":
            def measure(text):
                return len(text.encode("utf-8"))
        elif encoding == "o200k_base":
            try:
                import tiktoken
                tokenizer = tiktoken.get_encoding(encoding)
            except (ImportError, ValueError, OSError) as exc:
                raise ValueError("o200k_base requires the optional tiktoken package and its vocabulary") from exc

            def measure(text):
                return len(tokenizer.encode_ordinary(text))
        else:
            raise ValueError("expected utf8 or o200k_base encoding")
        text = self.project.context(chosen)
        used = measure(text)
        if budget is not None and used > budget:
            raise BudgetError(used, budget, encoding)
        skipped = []
        if expand:
            if budget is None:
                raise ValueError("expansion requires a budget")
            queue, seen = deque(chosen), set(chosen)
            while queue:
                key = queue.popleft()
                for other in sorted(self.calls[key]) + sorted(self.callers[key]):
                    if other in seen or other not in self.calls:
                        continue
                    seen.add(other)
                    candidate = self.project.context([*chosen, other])
                    size = measure(candidate)
                    if size <= budget:
                        text, used = candidate, size
                        chosen.append(other)
                        queue.append(other)
                    else:
                        skipped.append(other)
        return dict(context=text, included=chosen, skipped=skipped, used=used, encoding=encoding)


class BudgetError(ValueError):
    def __init__(self, used, budget, encoding):
        super().__init__(f"required context costs {used} {encoding}, budget is {budget}")
        self.details = dict(kind="budget", required=used, budget=budget, encoding=encoding, message=str(self))


def select(program, impact):
    from copy import copy
    result = copy(program)
    result.tests = [case for case in program.tests if case[0][0].data in impact["tests"]]
    return result
