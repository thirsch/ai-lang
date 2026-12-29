"""Assemble the standalone demo or the managed website. Never include local state."""

import argparse
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile


ROOT = Path(__file__).resolve().parents[1]
ASSETS = {name: "website/" + name for name in (
    "site.js", "site.css", "layers.svg", "logo.svg", "manrope.woff2",
    "jetbrains.woff2", "manrope-license.txt", "jetbrains-license.txt",
)}
ASSETS["reference.txt"] = "CORE.txt"


def application_files(app):
    files = {
        "public/index.php": app + "/index.php",
        "public/.htaccess": app + "/.htaccess",
    }
    for path in ("jit/Cache.php", "jit/Compiler.php", "jit/Emitter.php", "jit/Checker.php",
                 "jit/Parser.php", "jit/cli.php", "runtime.php", "stdlib/http.php", "stdlib/server.ai"):
        files["ai-lang/" + path] = path
    return files


def package(target):
    files = application_files("jit/public")
    files["src/table.ai"] = "demo/table.ai"
    files["README.md"] = "jit/README.md"
    files["README.de.md"] = "jit/README.de.md"
    files["LICENSE"] = "LICENSE"
    with ZipFile(target, "w", compression=ZIP_DEFLATED) as archive:
        for dest, path in files.items():
            archive.write(ROOT / path, dest)
        for folder in ("ai-lang", "src", "var"):
            archive.writestr(folder + "/.htaccess", "Require all denied\n")


def release(target, release_id):
    from tools.catalog import build as catalog
    files = application_files("website")
    for name in ("site.ai", "page.ai", "numbers.ai"):
        files["src/" + name] = "website/" + name
    for name, source in ASSETS.items():
        files["public/assets/" + name] = source
    files.update({
        "LICENSE": "LICENSE",
        "prepare.php": "deploy/prepare.php",
        "healthcheck.php": "deploy/health/healthcheck.php",
        "health-config.php": "deploy/health/health-config.php",
        "public/health.php": "deploy/health/public-health.php",
    })
    version = (ROOT / "VERSION").read_text(encoding="ascii").strip()
    with tempfile.TemporaryDirectory(prefix="ai-lang-release-") as tmp:
        stage = Path(tmp)
        catalog(stage / "public/registry", quiet=True)
        for dest, path in files.items():
            output = stage / dest
            output.parent.mkdir(exist_ok=True, parents=True)
            shutil.copyfile(ROOT / path, output, follow_symlinks=False)
        for folder in ("ai-lang", "src", "var"):
            (stage / folder).mkdir(exist_ok=True)
            (stage / folder / ".htaccess").write_text("Require all denied\n")
        result = subprocess.run([sys.executable, ROOT / "deploy/package-release.py", stage, target,
                                 release_id, "--version", version], check=True, stdout=subprocess.PIPE, text=True)
        return result.stdout


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("output", nargs="?", type=Path)
    cli.add_argument("--release", metavar="ID", help="Build a managed SSH release instead of the standalone ZIP")
    args = cli.parse_args()
    if args.release is not None:
        if not args.output:
            cli.error("--release requires an output ZIP")
        print(release(args.output, args.release), end="")
    else:
        target = args.output or ROOT / "build/ai-lang-all-inkl.zip"
        target.parent.mkdir(exist_ok=True, parents=True)
        package(target)
        print(target)
