"""Assemble and verify an offline SDK from the standalone CLI and a local Go distribution."""
import hashlib
import importlib.metadata
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import sysconfig
import tempfile
import zipfile

from native_build import ROOT, go_tool


def include_notices(sdk, binary):
    from PyInstaller.archive.readers import CArchiveReader

    notices = sdk / "licenses"
    shutil.copytree(ROOT / "tools/notices", notices)
    python_license = Path(sysconfig.get_path("stdlib")) / "LICENSE.txt"
    if not python_license.is_file():
        python_license = Path(sys.base_prefix) / "LICENSE.txt"
    shutil.copyfile(python_license, notices / "Python.txt")
    versions = [f"CPython {sys.version.split()[0]}"]
    for dist, filename in (("lark", "LICENSE"), ("pyinstaller", "COPYING.txt")):
        versions.append(f"{dist} {importlib.metadata.version(dist)}")
        source = next(p for p in importlib.metadata.files(dist) if p.as_posix().endswith("/licenses/" + filename))
        shutil.copyfile(source.locate(), notices / (dist + ".txt"))
    binaries = sorted(name for name, entry in CArchiveReader(str(binary)).toc.items() if entry[-1] == "b")
    system_libs = ("api-ms-win-", "ucrtbase.", "vcruntime", "msvcp")
    if not binaries or any("readline" in name.lower() or Path(name).name.lower().startswith(system_libs)
                           for name in binaries):
        raise RuntimeError("Review the CLI library inventory before shipping")
    (notices / "components.txt").write_text(
        "\n".join(versions + ["", "Bundled CLI binaries:"] + binaries) + "\n", encoding="utf-8")
    vendor = sdk / "vendor"
    for line in (vendor / "modules.txt").read_text(encoding="utf-8").splitlines():
        if line.startswith("# "):
            module = line.split()[1]
            license_file = vendor / module / "LICENSE"
            if not license_file.is_file() or not license_file.stat().st_size:
                raise RuntimeError(f"Missing license for {module}")


def smoke(sdk, suffix):
    with tempfile.TemporaryDirectory() as temp:
        work = Path(temp)
        env = dict(PATH="", HOME=temp, GOCACHE=str(work / "cache"), GOPATH=str(work / "modules"),
                   GOPROXY="off", GOSUMDB="off", GOTOOLCHAIN="local")
        for key in ("SYSTEMROOT", "TEMP", "TMP", "USERPROFILE", "LOCALAPPDATA"):
            if key in os.environ:
                env[key] = os.environ[key]

        def run(*cmd):
            return subprocess.check_output(cmd, cwd=work, text=True, env=env, timeout=300).strip()

        ai = sdk / ("ai" + suffix)
        run(ai, "init", "sample")
        run(ai, "build", "sample")
        if json.loads(run(sdk / ("ai-vm" + suffix), "sample/build/app.pyz")) != "Hello, ai-lang!":
            raise RuntimeError("native VM smoke test failed")
        for package in (ROOT / "stdlib/packages.txt").read_text().split():
            run(ai, "add", "std:" + package, "--project", "sample")
        run(ai, "test", "sample", "--vm")
        if json.loads(run(ai, "test", "sample", "--affected", "csv::decode", "--json"))["passed"] < 1:
            raise RuntimeError("offline test selection failed")
        exe = work / ("median" + suffix)
        run(ai, "build", "sample", "stats::median", "--native", "-o", exe)
        if json.loads(run(exe, "[[3,7,5]]")) != {"some": "5.0"}:
            raise RuntimeError("offline compiler returned an incorrect result")
        server = work / ("table" + suffix)
        run(ai, "build", sdk / "demo", "table::handle", "--native", "--http", "-o", server)
        with subprocess.Popen([server, "--port", "0", "--db", work / "test.sqlite"],
                              cwd=work, env=env, text=True, stdout=subprocess.PIPE) as proc:
            try:
                from urllib.request import urlopen
                url = proc.stdout.readline().split()[0]
                with urlopen(url + "/table", timeout=10) as response:
                    if json.load(response)["version"] != 0:
                        raise RuntimeError("offline SQLite server returned an incorrect result")
            finally:
                proc.terminate()


def assemble():
    go = go_tool()
    if not go:
        raise SystemExit("Install Go 1.26+ first")
    suffix = ".exe" if os.name == "nt" else ""
    command = "ai" + suffix
    binary = ROOT / "dist/standalone" / command
    if not binary.is_file():
        raise SystemExit("Build tools.standalone first")
    info = json.loads(subprocess.check_output([go, "env", "-json", "GOHOSTOS", "GOHOSTARCH", "GOROOT"]))
    version = (ROOT / "VERSION").read_text().strip()
    name = f"ai-lang-{version}-{info['GOHOSTOS']}-{info['GOHOSTARCH']}-sdk"
    out = ROOT / "dist" / (name + ".zip")
    goroot = Path(info["GOROOT"])
    # Keep temporary copies of demo/table.ai out of concurrent project scans.
    staging = ROOT / "build/.ai-cache"
    staging.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=staging) as temp:
        sdk = Path(temp) / name
        (sdk / "go/bin").mkdir(parents=True)
        shutil.copy2(binary, sdk / command)
        subprocess.run([binary, "build-vm", "-o", sdk / ("ai-vm" + suffix)],
                       env=dict(os.environ, PATH=str(Path(go).parent) + os.pathsep + os.environ["PATH"]), check=True)
        shutil.copy2(goroot / "bin" / ("go" + suffix), sdk / "go/bin")
        for part in ("src", "pkg/tool", "pkg/include", "lib"):
            shutil.copytree(goroot / part, sdk / "go" / part)
        for part in ("LICENSE", "PATENTS", "VERSION", "go.env"):
            shutil.copy2(goroot / part, sdk / "go")
        subprocess.run([go, "mod", "vendor", "-o", sdk / "vendor"], cwd=ROOT / "native",
                       env=dict(os.environ, GOWORK="off", GOTOOLCHAIN="local"), check=True)
        shutil.copy2(ROOT / "LICENSE", sdk)
        shutil.copy2(ROOT / "docs/sdk.md", sdk / "README.md")
        (sdk / "demo").mkdir()
        shutil.copy2(ROOT / "demo/table.ai", sdk / "demo")
        include_notices(sdk, binary)
        archive = Path(temp) / out.name
        with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED, compresslevel=5) as z:
            for path in sorted(sdk.rglob("*")):
                if path.is_file():
                    z.write(path, path.relative_to(temp).as_posix())
        # Verify the actual archive after relocation, outside the checkout.
        with tempfile.TemporaryDirectory(prefix="ai sdk ") as extracted, zipfile.ZipFile(archive) as z:
            for entry in z.infolist():
                path = Path(z.extract(entry, extracted))
                if entry.external_attr >> 16 & 0o111:
                    path.chmod(0o755)
            smoke(Path(extracted) / name, suffix)
        os.replace(archive, out)
    with out.open("rb") as file:
        sha = hashlib.file_digest(file, "sha256").hexdigest()
    out.with_suffix(".zip.sha256").write_text(f"{sha}  {out.name}\n", encoding="ascii")
    print(sha, out)


if __name__ == "__main__":
    assemble()
