import hashlib
import json
import subprocess
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from urllib.request import urlopen
from zipfile import ZipFile

from test_execution import PHP, ROOT
from test_jit import web
from tools.downloads import build
from tools.preview import preview


class PublicDownloads(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.out = Path(temp.name)
        self.version = (ROOT / "VERSION").read_text().strip()
        build(self.out)

    def unpack(self, kind):
        name = f"ai-lang-{self.version}-{kind}"
        with ZipFile(self.out / (name + ".zip")) as archive:
            archive.extractall(self.out)
        return self.out / name

    def test_archives(self):
        sums = (self.out / "SHA256SUMS").read_text()
        self.assertEqual(len(sums.splitlines()), 3)
        for line in sums.splitlines():
            digest, name = line.split()
            path = self.out / name
            self.assertEqual(hashlib.sha256(path.read_bytes()).hexdigest(), digest)
            with ZipFile(path) as archive:
                self.assertIsNone(archive.testzip())
                names = {p.removeprefix(path.stem + "/") for p in archive.namelist()}
                self.assertTrue({"VERSION", "LICENSE", "CORE.txt", "README.md"} <= names)
                self.assertFalse(any(p.startswith(("deploy/", "shared/", ".git", ".env", "dist/"))
                                     or p.endswith((".sqlite", ".key", ".pem", ".bundle")) for p in names))
        build(self.out)
        self.assertEqual((self.out / "SHA256SUMS").read_text(), sums)
        # A development checkout still links to the latest published downloads.
        if not self.version.endswith("-dev"):
            self.assertIn(f'version():S="{self.version}";', (ROOT / "website/page.ai").read_text())
            extension = json.loads((ROOT / "editors/vscode/package.json").read_text())
            self.assertEqual(extension["version"], self.version)

    def test_interpreter_packages(self):
        for kind in ("starter", "examples"):
            directory = self.unpack(kind)
            def cli(*args):
                return subprocess.check_output([sys.executable, "ai.py", *args], cwd=directory, text=True)
            self.assertEqual(cli("--version").strip(), "ai-lang " + self.version)
            self.assertEqual(json.loads(cli("run", "hello", "hello::greet", '["World"]')), "Hello, World!")
            self.assertIn("tests passed", cli("test", "."))
            if kind == "starter":
                self.assertEqual(json.loads(cli("run", "src", "home::title")), "Hello, ai-lang!")
            else:
                self.assertEqual(json.loads(cli("run", "website", "numbers::sum", '[[12,18,12]]')), 42)

    @unittest.skipUnless(PHP, "requires optional PHP")
    def test_php_package(self):
        root = self.unpack("php")
        self.assertFalse(list(root.rglob("*.py")))
        subprocess.run([PHP, "ai-lang/jit/cli.php", "test", "src", "var/test"],
                       cwd=root, check=True, capture_output=True)
        with web(root) as port:
            with urlopen(f"http://127.0.0.1:{port}/", timeout=5) as response:
                self.assertIn(b"<h1>Hello, ai-lang!</h1>", response.read())

    def test_interpreted_site(self):
        with preview(0) as server:
            thread = threading.Thread(target=server.serve_forever)
            thread.start()
            try:
                url = f"http://127.0.0.1:{server.server_port}"
                for path, text in [("/", b"lang='en'"), ("/de", b"lang='de'"),
                                   ("/assets/site.js", b"/run/"), ("/assets/reference.txt", b"@mod;")]:
                    with urlopen(url + path, timeout=5) as response:
                        data = response.read()
                        self.assertIn(text, data)
                        if path in ("/", "/de"):
                            self.assertIn(b"AI agents" if path == "/" else b"KI-Agenten", data)
                            for item in (b"ai ctx examples store::quote", b"~load", b"ai check", b"ai test",
                                         b"/docs/ai-workflow.md", b"/docs/benchmarks.md", b"/docs/tooling.md",
                                         b"/registry/index.json", b"orders@0.1.0", b"ai debug shop",
                                         b"ai impact examples", b"--affected store::quote", b"ai edit"):
                                self.assertIn(item, data)
                        if path in ("/", "/de") and not self.version.endswith("-dev"):
                            self.assertIn(f"/releases/tag/v{self.version}'".encode(), data)
                            self.assertIn(f"/releases/download/v{self.version}/ai-lang-{self.version}-starter.zip".encode(), data)
                            self.assertIn(b"./ai build hello --native", data)
                with urlopen(url + "/run/sum", data=b"[12,18,12]", timeout=5) as response:
                    self.assertEqual(response.read(), b"42")
            finally:
                server.shutdown()
                thread.join()
