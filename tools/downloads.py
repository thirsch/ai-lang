"""Build reproducible public release archives from an explicit list of files."""
import argparse
import hashlib
import re
import stat
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

from tools.pack_jit import ROOT, application_files


def downloads():
    common = {name: name for name in ("LICENSE", "VERSION", "CORE.txt")}
    python = {name: name for name in (
        "ai", "ai.py", "ai.lark", "agent_tools.py", "agent_session.py", "agent_format.py", "toon.py",
        "requirements.txt", "checking.py", "decimal_value.py",
        "interpreter.py", "language.py", "server_host.py", "transpiler.py", "ai_compiler.py", "vm.py",
        "packages.py", "registry.py", "debugger.py", "language_server.py", "native_build.py", "native/runtime.go",
        "native/http.go", "native/sqlite.go", "native/vm.go", "native/go.mod", "native/go.sum",
        *(f"stdlib/packages/{name}/{file}" for name in (ROOT / "stdlib/packages.txt").read_text().split()
          for file in ("ai.json", name + ".ai")),
        "stdlib/server.ai", "stdlib/http.php", "runtime.php", "hello/hello.ai",
    )}
    home = {"src/home.ai": "starter/src/home.ai"}
    samples = {name: name for name in (
        "examples/bill.ai", "examples/store.ai", "examples/view.ai", "demo/table.ai",
        "website/numbers.ai", "tests/fixtures/features.ai", "samples/generics/pairs.ai",
        "samples/generics/collections.ai", "samples/orders/orders.ai", "samples/orders/ai.json",
        "samples/inventory/inventory.ai", "samples/inventory/ai.json", "samples/inventory/README.md",
        "docs/ai-workflow.md", "docs/ai-workflow.de.md",
    )}
    return {
        "starter": common | python | home | {"README.md": "docs/downloads/starter.md"},
        "examples": common | python | samples | {"README.md": "docs/downloads/examples.md"},
        "php": common | application_files("starter/public") | home | {"README.md": "docs/downloads/php.md"},
    }


def build(output):
    version = (ROOT / "VERSION").read_text(encoding="ascii").strip()
    if not re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+(?:-dev)?", version):
        raise ValueError("VERSION must be MAJOR.MINOR.PATCH with an optional -dev suffix")
    output.mkdir(parents=True, exist_ok=True)
    checksums = []
    for kind, files in downloads().items():
        name = f"ai-lang-{version}-{kind}"
        path = output / f"{name}.zip"
        with ZipFile(path, "w") as archive:
            data = {}
            for dest, source in files.items():
                file = ROOT / source
                if file.is_symlink() or not file.resolve().is_relative_to(ROOT):
                    raise ValueError(f"Unexpected source path: {source}")
                data[dest] = file.read_bytes()
            if kind == "php":
                for private in ("src", "var", "ai-lang"):
                    data[f"{private}/.htaccess"] = b"Require all denied\n"
            for dest, body in sorted(data.items()):
                entry = ZipInfo(f"{name}/{dest}", (2020, 1, 1, 0, 0, 0))
                entry.create_system = 3
                entry.external_attr = (stat.S_IFREG | (0o755 if dest == "ai" else 0o644)) << 16
                archive.writestr(entry, body, compress_type=ZIP_DEFLATED)
        checksums.append(f"{hashlib.sha256(path.read_bytes()).hexdigest()}  {path.name}\n")
    (output / "SHA256SUMS").write_text("".join(checksums), encoding="ascii")


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("output", nargs="?", type=Path, default=ROOT / "dist/downloads")
    args = cli.parse_args()
    build(args.output)
    print((args.output / "SHA256SUMS").read_text(), end="")
