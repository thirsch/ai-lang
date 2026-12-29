# PyInstaller build specification. SPECPATH is supplied by PyInstaller.
from pathlib import Path
from PyInstaller.utils.hooks import copy_metadata

root = Path(SPECPATH).parent
sources = (
    "ai.lark", "VERSION", "LICENSE", "stdlib/http.php", "stdlib/server.ai",
    *(f"stdlib/packages/{name}/{file}" for name in (root / "stdlib/packages.txt").read_text().split()
      for file in ("ai.json", name + ".ai")),
    "native/http.go", "native/sqlite.go", "native/vm.go", "native/go.mod", "native/go.sum",
    "native/runtime.go", "runtime.php", "vm.py", "interpreter.py", "decimal_value.py",
)
data = [(str(root / name), str(Path(name).parent)) for name in sources]
a = Analysis([str(root / "ai.py")], datas=data + copy_metadata("lark"), excludes=["readline", "tiktoken"])

# Use the system Universal CRT and the separately installed Visual C++ runtime.
def application_file(entry):
    name = Path(entry[0]).name.lower()
    return not name.startswith(("api-ms-win-", "ucrtbase.", "vcruntime", "msvcp"))


a.binaries = list(filter(application_file, a.binaries))
a.datas = list(filter(application_file, a.datas))
exe = EXE(PYZ(a.pure), a.scripts, a.binaries, a.datas, [], name="ai", console=True, upx=False)
