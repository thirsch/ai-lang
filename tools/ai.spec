# PyInstaller build specification. SPECPATH is supplied by PyInstaller.
from pathlib import Path
from PyInstaller.utils.hooks import copy_metadata

root = Path(SPECPATH).parent
sources = (
    "ai.lark", "VERSION", "LICENSE", "stdlib/http.php", "stdlib/server.ai",
    "stdlib/packages/stats/ai.json", "stdlib/packages/stats/stats.ai",
    "stdlib/packages/text/ai.json", "stdlib/packages/text/text.ai",
    "stdlib/packages/dates/ai.json", "stdlib/packages/dates/dates.ai",
    "stdlib/packages/lists/ai.json", "stdlib/packages/lists/lists.ai",
    "stdlib/packages/math/ai.json", "stdlib/packages/math/math.ai",
    "native/http.go", "native/sqlite.go", "native/vm.go", "native/go.mod", "native/go.sum",
    "native/runtime.go", "runtime.php", "vm.py", "interpreter.py", "decimal_value.py",
)
data = [(str(root / name), str(Path(name).parent)) for name in sources]
a = Analysis([str(root / "ai.py")], datas=data + copy_metadata("lark"), excludes=["readline"])

# Use the system Universal CRT and the separately installed Visual C++ runtime.
def application_file(entry):
    name = Path(entry[0]).name.lower()
    return not name.startswith(("api-ms-win-", "ucrtbase.", "vcruntime", "msvcp"))


a.binaries = list(filter(application_file, a.binaries))
a.datas = list(filter(application_file, a.datas))
exe = EXE(PYZ(a.pure), a.scripts, a.binaries, a.datas, [], name="ai", console=True, upx=False)
