"""Stateless proposals over an incremental, disk-backed project snapshot."""
import copy
import json
import os
from pathlib import Path
import stat
import sys
import tempfile

from lark import UnexpectedInput

from agent_tools import Analysis, require_targets, revision, select
from ai_compiler import compile_program
from interpreter import test
from language import Diagnostic
import packages
from vm import image


def local_file(root, path):
    own = packages.files(root, package=(root / "ai.json").is_file())
    if path not in own or path.is_symlink() or path.name == "server.ai" and path.parent.name == "stdlib":
        raise ValueError("can only edit local project files")


def commit(root, sources, path, text):
    local_file(root, path)
    mode = stat.S_IMODE(path.stat().st_mode)
    file = tempfile.NamedTemporaryFile(dir=path.parent, delete=False)
    temp = Path(file.name)
    try:
        with file:
            file.write(text.encode())
        temp.chmod(mode)
        if packages.sources(root) != sources:
            raise ValueError("project changed during verification; request fresh context")
        os.replace(temp, path)
    finally:
        temp.unlink(missing_ok=True)


def replace_tokens(parser, body, change):
    """Map a unique compact context fragment back to original source offsets."""
    if (not isinstance(change, dict) or change.keys() != {"old", "new"}
            or not all(isinstance(s, str) for s in change.values())):
        raise ValueError("expected replace with old and new strings")
    tokens = list(parser.lex(body))
    pattern = list(parser.lex(change["old"]))
    size = len(pattern)
    if not size:
        raise ValueError("empty replacement pattern")
    matches = [i for i in range(len(tokens) - size + 1) if tokens[i:i + size] == pattern]
    if len(matches) != 1:
        raise ValueError(f"expected exactly one matching token sequence, found {len(matches)}")
    index = matches[0]
    first, last = tokens[index], tokens[index + size - 1]
    # Comments do not appear in ctx. Do not silently delete them.
    for left, right in zip(tokens[index:index + size - 1], tokens[index + 1:index + size]):
        if "//" in body[left.end_pos:right.start_pos]:
            raise ValueError("replacement would remove a comment")
    return body[:first.start_pos] + change["new"] + body[last.end_pos:]


def propose(project, key, req):
    node = project.function(key)
    module, name = key.split("::")
    path, code = project.sources[module]
    examples = req.get("examples", [])
    if not isinstance(examples, list) or not all(isinstance(s, str) for s in examples):
        raise ValueError("expected an array of inline examples")
    if ("body" in req) == ("replace" in req):
        raise ValueError("provide either body or replace")
    # Parse fragments independently: a model must not introduce a declaration
    # or replace an existing example by closing the surrounding expression.
    parser = project.parser()
    start = node.children[0].meta.end_pos
    end = node.meta.end_pos
    tokens = list(parser.lex(code[start:end]))
    start_body = start + tokens[1].start_pos
    end_body = start + tokens[-2].end_pos
    try:
        body = (replace_tokens(parser, code[start_body:end_body], req["replace"])
                if "replace" in req else req["body"])
        if not isinstance(body, str):
            raise ValueError("expected a body string")
        parser.parse(body, start="expr")
        for sample in examples:
            tree = parser.parse(sample, start="example")
            if tree.children[0].children[0].children[0].children != [name]:
                raise ValueError(f"expected a local #{name} example")
    except UnexpectedInput as exc:
        raise ValueError(f"invalid edit at fragment {exc.line}:{exc.column}: {exc}") from exc
    newline = "\r\n" if "\r\n" in code else "\n"
    body = body.replace("\r\n", "\n").replace("\n", newline)
    last = list(parser.lex(body))[-1]
    if "//" in body[last.end_pos:]:
        body += newline
    replacement = body + code[end_body:end]
    if examples:
        # Insert after a trailing source comment if one belongs to this line.
        if code[end:].lstrip(" \t").startswith("//"):
            after = code.find("\n", end)
            after = len(code) if after == -1 else after
            if code[after - 1:after] == "\r":
                after -= 1
            replacement += code[end:after]
            end = after
        replacement += newline + newline.join(s.replace("\r\n", "\n").replace("\n", newline) for s in examples)
        if not code[end:].startswith(("\n", "\r\n")):
            replacement += newline
    text = code[:start_body] + replacement + code[end:]
    return path, text


class Session:
    def __init__(self, root, editor, failure, limit, writable):
        self.root = root
        self.worker = editor()
        self.failure = failure
        self.limit = limit
        self.writable = writable
        self.compiled = {}
        self.sources = None

    def refresh(self):
        sources = packages.sources(self.root)
        if self.sources != sources:
            self.worker.report(self.root, "{}", sources=sources)
            self.analysis = Analysis(self.worker.project, self.worker.program)
            self.revision = revision(self.worker.project)
            self.sources = sources

    def verify(self, program):
        previous = self.compiled.copy()
        compiled = image(compile_program(program, cache=self.compiled))
        reused = sum(previous.get(k) is item for k, item in self.compiled.items())
        return dict(passed=test(program, compiled=compiled, limit=self.limit), reusedBytecode=reused)

    def edit(self, req, targets, write):
        require_targets(self.worker.project, targets)
        if len(targets) != 1:
            raise ValueError("edit requires one target")
        key = targets[0]
        if write and not req.get("revision"):
            raise ValueError("write requires the revision from ctx")
        path, text = propose(self.worker.project, key, req)
        local_file(self.root, path)
        trial = copy.copy(self.worker)
        report = trial.report(self.root, json.dumps({str(path): text}), sources=self.sources)
        impact = Analysis(trial.project, trial.program).impact(targets)
        if not impact["selected"]:
            raise ValueError("no affected examples; add a test with the proposal")
        verified = self.verify(select(trial.program, impact))
        if write:
            commit(self.root, self.sources, path, text)
            self.worker = trial
            self.sources = None
        return dict(written=write, candidate=revision(trial.project), impact=impact,
                    reusedBodies=report["reused"], **verified)

    def fix(self, write):
        sources = packages.sources(self.root)
        try:
            self.worker.report(self.root, "{}", sources=sources)
        except Diagnostic as error:
            exc = error.__cause__
            if error.details["kind"] != "syntax" or not hasattr(exc, "expected"):
                raise
            path = Path(error.details["file"])
            local_file(self.root, path)
            source = dict(sources)[path]
            pos = len(source) if exc.token.type == "$END" else exc.token.start_pos
            options = []
            for kind, token in (("SEMICOLON", ";"), ("COMMA", ","), ("COLON", ":"),
                                ("RPAR", ")"), ("RSQB", "]"), ("RBRACE", "}")):
                if kind not in exc.expected:
                    continue
                text = source[:pos] + token + source[pos:]
                trial = copy.copy(self.worker)
                try:
                    trial.report(self.root, json.dumps({str(path): text}), sources=sources)
                except ValueError:
                    continue
                options.append((trial, token, text))
            if len(options) != 1:
                raise
            trial, token, text = options[0]
            verified = self.verify(trial.program)
            if write:
                commit(self.root, sources, path, text)
            return dict(ok=True, written=write, file=str(path), offset=pos, insert=token, **verified)
        return dict(ok=True, written=False, insert=None)

    def request(self, req):
        if not isinstance(req, dict) or not isinstance(req.get("op"), str):
            raise ValueError("expected an object with an op")
        op = req["op"]
        allowed = {"ctx": {"targets", "budget", "encoding", "expand"}, "impact": {"targets"},
                   "explain": {"targets"}, "test": {"targets"}, "lint": set(), "snapshot": set(),
                   "edit": {"targets", "body", "replace", "examples", "write"}}
        if op not in allowed or req.keys() - allowed[op] - {"op", "revision", "id"}:
            raise ValueError("unknown operation or request field")
        write = req.get("write", False)
        if not isinstance(write, bool) or not isinstance(req.get("expand", False), bool):
            raise ValueError("write and expand must be booleans")
        if write and not self.writable:
            raise ValueError("writing requires --write")
        self.refresh()
        if "revision" in req and req["revision"] != self.revision:
            raise ValueError("stale revision; request fresh context")
        a = self.analysis
        targets = req.get("targets")
        if op == "ctx":
            result = a.context(targets, req.get("budget"), req.get("encoding", "utf8"), req.get("expand", False))
        elif op == "edit":
            result = self.edit(req, targets, write)
        elif op == "test":
            impact = a.impact(targets) if "targets" in req else None
            result = dict(impact=impact, **self.verify(select(a.program, impact) if impact else a.program))
        elif op in ("lint", "snapshot"):
            result = getattr(a, op)()
        else:
            result = getattr(a, op)(targets)
        return dict(ok=True, revision=self.revision, **result)

    def stream(self, responses=None):
        for line in sys.stdin.buffer:
            req = None
            try:
                req = json.loads(line.decode())
                if responses and isinstance(req, dict) and "id" in req:
                    # Check echoed data before a request can modify the project.
                    json.dumps(req["id"], ensure_ascii=False, allow_nan=False).encode("utf-8")
                reply = self.request(req)
            except (ValueError, OSError, RecursionError, OverflowError) as exc:
                reply = self.failure(exc)
            if isinstance(req, dict) and "id" in req:
                reply["id"] = req["id"]
            if responses:
                try:
                    responses.write(reply)
                except (ValueError, RecursionError, OverflowError) as exc:
                    responses.write(self.failure(exc))
            else:
                print(json.dumps(reply, separators=(",", ":")), flush=True)
