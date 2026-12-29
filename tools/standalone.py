"""Build and smoke-test the ai CLI with an embedded Python interpreter."""

import os
import json
import subprocess
import sys
import tempfile
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def build():
    out = ROOT / "dist/standalone"
    work = ROOT / "build/standalone"
    work.mkdir(parents=True, exist_ok=True)
    subprocess.run([sys.executable, "-m", "PyInstaller", "--noconfirm", "--log-level", "WARN",
                    "--distpath", out, "--workpath", work, ROOT / "tools/ai.spec"], check=True, cwd=ROOT)
    binary = out / ("ai.exe" if os.name == "nt" else "ai")
    with tempfile.TemporaryDirectory() as temp:
        env = {k: v for k, v in os.environ.items() if not k.startswith(("PYTHON", "VIRTUAL_ENV"))}
        env["PATH"] = str(out)

        def cli(*args, stdin=None):
            return subprocess.check_output([binary, *args], cwd=temp, env=env, input=stdin,
                                           text=True, timeout=90).strip()

        cli("init")
        ctx = json.loads(cli("ctx", ".", "main::main", "--budget", "256", "--json"))
        proposal = json.dumps(dict(op="edit", targets=["main::main"], revision=ctx["revision"],
                                   body='"Hello, ai-lang!"'))
        if json.loads(cli("agent", ".", stdin=proposal + "\n")).get("passed") != 1:
            raise RuntimeError("standalone agent verification failed")
        if not cli("test", ".", "--format", "toon").startswith("ok: true\npassed: 1\n"):
            raise RuntimeError("standalone TOON response failed")
        if "toon" not in json.loads(cli("agent", ".", "--format", "toon", stdin=proposal + "\n")):
            raise RuntimeError("standalone TOON framing failed")
        if cli("debug", stdin="continue\n") != '"Hello, ai-lang!"':
            raise RuntimeError("standalone debugger failed")
        request = b'{"jsonrpc":"2.0","id":1,"method":"initialize","params":{}}'
        output = subprocess.check_output([binary, "lsp"], cwd=temp, env=env, timeout=30,
                                         input=b"Content-Length: %d\r\n\r\n" % len(request) + request)
        if b"ai.context" not in output:
            raise RuntimeError("standalone language server failed")
        cli("add", "std:stats")
        cli("add", "std:toon")
        cli("check")
        cli("test", "--vm")
        cli("check", ROOT)
        cli("test", ROOT / "website")
        cli("transpile", "-o", "app.php")
        cli("build")
        compiled = subprocess.check_output([sys.executable, "-I", "-S", "build/app.pyz"],
                                           cwd=temp, text=True).strip()
        if cli("run") != compiled or cli("exec", "build/app.pyz") != compiled or compiled != '"Hello, ai-lang!"':
            raise RuntimeError("standalone smoke test failed")
    print(binary)


if __name__ == "__main__":
    build()
