"""Package only the editor extension, its documentation and license."""
from pathlib import Path
import shutil
import subprocess
import tempfile


ROOT = Path(__file__).resolve().parents[1]


if __name__ == "__main__":
    vsce = shutil.which("vsce")
    if not vsce:
        raise SystemExit("Install @vscode/vsce and add vsce to PATH")
    version = (ROOT / "VERSION").read_text().strip()
    dest = ROOT / f"dist/ai-lang-{version}.vsix"
    dest.parent.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory() as temp:
        for name in ("package.json", "README.md", "language.json", "grammar.json", "extension.js", "symbols.js"):
            shutil.copyfile(ROOT / "editors/vscode" / name, Path(temp) / name)
        shutil.copyfile(ROOT / "LICENSE", Path(temp) / "LICENSE")
        subprocess.run([vsce, "package", "--no-dependencies", "--out", dest], cwd=temp, check=True)
