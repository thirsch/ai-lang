import base64
import hashlib
import http.client
import json
import subprocess
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path
from zipfile import ZipFile

from test_jit import PHP, ROOT, request, web
from tools.pack_jit import release


PHP85 = PHP and subprocess.run([PHP, "-r", "exit(PHP_MAJOR_VERSION == 8 && PHP_MINOR_VERSION == 5 ? 0 : 1);"]).returncode == 0


class Release(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.config = json.loads((ROOT / "deploy/config.example.json").read_text())

    def unpack(self, name):
        folder = self.root / name
        path = folder / "release.zip"
        release(path, name)
        self.assertEqual(hashlib.sha256(path.read_bytes()).hexdigest(),
                         (folder / "release.zip.sha256").read_text().strip())
        with ZipFile(path) as archive:
            manifest = json.loads(archive.read("release.json"))
            self.assertEqual(manifest, {"format": 1, "id": name, "version": (ROOT / "VERSION").read_text().strip()})
            self.assertEqual({p for p in archive.namelist() if p.startswith("public/") and p.count("/") == 1},
                             {"public/.htaccess", "public/index.php", "public/health.php"})
            self.assertEqual({p for p in archive.namelist() if p.startswith("src/")},
                             {"src/.htaccess", "src/site.ai", "src/numbers.ai", "src/page.ai"})
            self.assertIn("public/assets/site.css", archive.namelist())
            self.assertIn("public/assets/site.js", archive.namelist())
            self.assertIn(b"health", archive.read("public/.htaccess"))
            for entry in archive.namelist():
                self.assertNotIn(entry, self.config["shared"])
                self.assertNotIn(entry, {"deployment.json", ".deploy-ready.json", "health-client.json"})
                self.assertFalse(entry.startswith(("deploy/", "var/cache/", "var/data/")))
                self.assertFalse(entry.endswith((".py", ".sqlite", ".sh", "/table.ai")))
                if entry.startswith("public/"):
                    self.assertFalse(entry.endswith(".ai"))
            archive.extractall(folder)
        return folder

    def test_artifact(self):
        self.unpack("test-build")

    def setup_shared(self):
        self.shared = self.root / "shared"
        self.shared.mkdir()
        subprocess.run([PHP, ROOT / "deploy/init-health-auth.php", self.shared, "test"],
                       check=True, capture_output=True)
        client = json.loads((self.shared / "health-client.json").read_text())
        token = base64.b64encode(f"{client['username']}:{client['password']}".encode()).decode()
        self.headers = {"Authorization": f"Basic {token}"}

    def prepare(self, name):
        folder = self.unpack(name)
        for dest, source in self.config["shared"].items():
            (folder / dest).symlink_to(self.shared / source)
        for executable, *args in self.config["prepare"]:
            self.assertEqual(executable, "php85")
            result = subprocess.run([PHP, *args], cwd=folder, capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stderr)
        return folder

    @unittest.skipUnless(PHP85, "SSH release requires PHP 8.5")
    def test_website_and_private_generations(self):
        self.setup_shared()
        first = self.prepare("one")
        second = self.prepare("two")
        self.assertFalse((first / "var/cache").samefile(second / "var/cache"))
        with web(second) as port:
            with closing(http.client.HTTPConnection("127.0.0.1", port, timeout=5)) as client:
                for path, status in (("/", 200), ("/de", 200), ("/table", 404), ("/src/site.ai", 404)):
                    client.request("GET", path)
                    response = client.getresponse()
                    self.assertEqual(response.status, status)
                    self.assertEqual(response.getheader("Content-Type"), "text/html; charset=utf-8")
                    html = response.read().decode()
                    if status == 200:
                        self.assertIn("lang='en'" if path == "/" else "lang='de'", html)
                        self.assertIn("id='examples'", html)
            self.assertEqual(request(port, "/run/sum", "[1,2,-3]"), (200, 0))
            self.assertEqual(request(port, "/run/twice", "[1,2,-3]"), (200, [2,4,-6]))
            self.assertEqual(request(port, "/run/positive", "[1,2,-3]"), (200, [1,2]))
            self.assertEqual(request(port, "/run/sum", '["a"]')[0], 400)
            self.assertEqual(request(port, "/run/sum", "0"*129)[0], 413)
            self.assertEqual(request(port, "/play", "[]")[0], 404)
            (second / "src/numbers.ai").write_text("@numbers;bad():I=false;")
            result = subprocess.run([PHP, "prepare.php"], cwd=second, capture_output=True)
            self.assertNotEqual(result.returncode, 0)
            self.assertEqual(request(port, "/run/sum", "[9,1]"), (200, 10))
            self.assertFalse(list(self.root.rglob("*.sqlite")))

    def health(self, port, authorized=True):
        with closing(http.client.HTTPConnection("127.0.0.1", port, timeout=5)) as client:
            client.request("GET", "/health.php", headers=self.headers if authorized else {})
            response = client.getresponse()
            return response.status, response.getheader("X-Health-Cache"), json.loads(response.read())

    @unittest.skipUnless(PHP85, "SSH release requires PHP 8.5")
    def test_http_health(self):
        self.setup_shared()
        folder = self.prepare("probe")
        config = folder / "health-config.php"
        self.assertIn("'cache_ttl_seconds' => 10", config.read_text())
        state = self.shared / "health-cache/health-state.json"
        with web(folder, "health.php") as a, web(folder, "health.php") as b:
            self.assertEqual(self.health(a, False)[0], 401)
            self.assertFalse(state.exists())
            with ThreadPoolExecutor(max_workers=2) as pool:
                responses = list(pool.map(self.health, [a, b]))
            self.assertEqual(sum(r[1] == "MISS" for r in responses), 1)
            status, cache, report = self.health(a)
            self.assertEqual((status, cache, report["release"], report["deployed_at"]), (200, "HIT", "probe", None))
            self.assertNotIn("database", report["checks"])
            self.assertEqual(report["checks"]["jit"], "ok")
            self.assertEqual(report["checks"]["assets"], "ok")
            self.assertEqual(self.health(b, False)[0], 401)
            stamp = "2026-12-27T18:00:00.123456Z"
            (folder / "deployment.json").write_text(json.dumps({
                "release": "probe", "activation_id": "a" * 32, "deployed_at": stamp,
            }))
            self.assertEqual(self.health(b)[:2], (503, "WAIT"))
            (folder / "public/assets/site.js").unlink()
            # Expire the private fixture deterministically, even on a busy CI runner.
            cached = json.loads(state.read_bytes())
            cached["not_before"] -= 10
            state.write_text(json.dumps(cached))
            status, cache, error = self.health(a)
            self.assertEqual((status, cache, error["deployed_at"]), (503, "MISS", stamp))
            self.assertNotEqual(error["check_id"], report["check_id"])
            self.assertEqual(error["checks"]["assets"], "failed")
            self.assertNotIn(str(self.root), json.dumps(error))
            self.assertEqual(self.health(b), (503, "HIT", error))
