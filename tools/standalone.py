"""Build and smoke-test the ai CLI with an embedded Python interpreter."""

import os
import subprocess
import sys
import tempfile
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def build():
    out = ROOT / "dist/standalone"
    work = ROOT / "build/standalone"
    work.mkdir(parents=True, exist_ok=True)
    command = [
        sys.executable, "-m", "PyInstaller", "--onefile", "--noconfirm",
        "--log-level", "WARN", "--name", "ai", "--distpath", str(out),
        "--workpath", str(work), "--specpath", str(work),
        "--copy-metadata", "lark",
        "--exclude-module", "readline",
    ]
    for path in ("ai.lark", "VERSION", "LICENSE", "stdlib/http.php", "stdlib/server.ai",
                 "stdlib/packages/stats/ai.json", "stdlib/packages/stats/stats.ai",
                 "stdlib/packages/text/ai.json", "stdlib/packages/text/text.ai",
                 "native/http.go", "native/sqlite.go", "native/vm.go", "native/go.mod", "native/go.sum",
                 "native/runtime.go", "runtime.php", "vm.py", "interpreter.py", "decimal_value.py"):
        command.extend(["--add-data", f"{ROOT / path}{os.pathsep}{Path(path).parent}"])
    subprocess.run([*command, str(ROOT / "ai.py")], check=True, cwd=ROOT)
    binary = out / ("ai.exe" if os.name == "nt" else "ai")
    with tempfile.TemporaryDirectory() as temp:
        env = {k: v for k, v in os.environ.items() if not k.startswith(("PYTHON", "VIRTUAL_ENV"))}
        env["PATH"] = str(out)

        def cli(*args):
            return subprocess.check_output([binary, *args], cwd=temp, env=env, text=True).strip()

        cli("init")
        cli("add", "std:stats")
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
