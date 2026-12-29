"""Interactive, replay-only debugger for the reference evaluator."""
import json
import sys
from dataclasses import dataclass

from interpreter import Interpreter, Replay, arguments, external


@dataclass
class Frame:
    name: str
    line: int = 0
    env: dict | None = None


class Quit(Exception):
    pass


class Debugger(Interpreter):
    def __init__(self, program, project, replay):
        super().__init__(program, replay)
        self.source = {k: body.splitlines() for k, (_, body) in project.sources.items()}
        self.frames = []
        self.breaks = set()
        self.depth = 1

    def breakpoint(self, target):
        fn = self.program.functions.get(target)
        if fn and fn.body:
            return target
        module, _, line = target.partition(":")
        if module in self.source and line.isdecimal() and 1 <= int(line) <= len(self.source[module]):
            return f"{module}:{int(line)}"
        raise ValueError(f"unknown breakpoint {target}; use module::function or module:line")

    def call(self, name, args):
        fn = self.program.functions.get(name)
        if not fn or not fn.body:
            return super().call(name, args)
        self.frames.append(Frame(name))
        try:
            return super().call(name, args)
        finally:
            self.frames.pop()

    def eval(self, expr, env):
        frame = self.frames[-1]
        if frame.line != expr.line:
            module = frame.name.partition("::")[0]
            entry = not frame.line
            frame.line, frame.env = expr.line, env
            if (self.depth is None or len(self.frames) <= self.depth or
                    entry and frame.name in self.breaks or f"{module}:{frame.line}" in self.breaks):
                self.prompt()
        else:
            frame.env = env
        return super().eval(expr, env)

    def prompt(self):
        def display(text):
            print(text, file=sys.stderr, flush=True)

        def location(frame):
            source = self.source[frame.name.partition("::")[0]]
            return f"{frame.name}:{frame.line}  {source[frame.line - 1].strip()}"

        display(location(self.frames[-1]))
        while True:
            print("(ai) ", end="", file=sys.stderr, flush=True)
            raw = sys.stdin.readline()
            cmd, _, arg = raw.strip().partition(" ")
            arg = arg.strip()
            if not raw or cmd in ("q", "quit"):
                raise Quit
            if cmd in ("c", "continue", "s", "step", "n", "next", "f", "finish"):
                self.depth = {"c": 0, "s": None, "n": len(self.frames), "f": len(self.frames)-1}[cmd[0]]
                return
            if cmd in ("bt", "where"):
                for i, frame in enumerate(reversed(self.frames)):
                    display(f"#{i} {location(frame)}")
            elif cmd in ("locals", "p", "print"):
                env = self.frames[-1].env
                if arg and arg not in env:
                    display(f"unknown variable {arg}")
                else:
                    display(json.dumps(external(env[arg] if arg else env), ensure_ascii=False))
            elif cmd in ("b", "break", "clear"):
                if arg:
                    try:
                        target = self.breakpoint(arg)
                    except ValueError as exc:
                        display(str(exc))
                        continue
                    (self.breaks.discard if cmd == "clear" else self.breaks.add)(target)
                elif cmd == "clear":
                    self.breaks.clear()
                display("Breakpoints: " + ", ".join(sorted(self.breaks)))
            else:
                display("step | next | finish | continue | locals | print NAME | where | "
                        "break [TARGET] | clear [TARGET] | quit")


def debug(program, project, name, args, steps, breakpoints):
    if name not in program.functions or not program.functions[name].body:
        raise ValueError(f"unknown function {name}")
    replay = Replay(program, steps)
    debugger = Debugger(program, project, replay)
    if breakpoints:
        debugger.breaks = {debugger.breakpoint(b) for b in breakpoints}
        debugger.depth = 0
    try:
        result = debugger.call(name, arguments(program, name, args))
    except Quit:
        return None
    replay.finish()
    return result
