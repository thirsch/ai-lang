"""Static, read-only registry protocol. All publication writes stay local."""
import hashlib
from http.client import HTTPException
import json
import os
from pathlib import Path
import re
import tempfile
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, build_opener


VERSION = r"[0-9]+\.[0-9]+\.[0-9]+"
SPEC = re.compile(r"([a-z][a-z0-9_-]{0,62})@(" + VERSION + ")")
HASH = re.compile(r"[0-9a-f]{64}")
MAX_BYTES = 8 * 1024 * 1024
PUBLIC = "https://ai-lang.thirsch.de/registry"


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


def encode(value):
    return (json.dumps(value, separators=(",", ":"), sort_keys=True, ensure_ascii=False) + "\n").encode()


def digest(blob):
    return hashlib.sha256(blob).hexdigest()


def read(base, filename):
    if not base:
        raise ValueError("specify --registry URL or set AI_REGISTRY")
    if "://" in base:
        url = urlsplit(base)
        if (not url.hostname or url.username is not None or url.query or url.fragment or
                not (url.scheme == "https" or url.scheme == "http" and
                     url.hostname in ("127.0.0.1", "::1", "localhost"))):
            raise ValueError("registry requires HTTPS, a loopback URL or a local directory")
        try:
            stream = build_opener(NoRedirect).open(base.rstrip("/") + "/" + filename, timeout=15)
        except HTTPException as error:
            raise ValueError(f"registry request failed: {error}") from error
    else:
        stream = (Path(base) / filename).open("rb")
    with stream:
        try:
            blob = stream.read(MAX_BYTES + 1)
        except HTTPException as error:
            raise ValueError(f"registry read failed: {error}") from error
    if len(blob) > MAX_BYTES:
        raise ValueError("registry response exceeds 8 MiB")
    return blob


def index(base):
    entries = json.loads(read(base, "index.json"))
    if not isinstance(entries, dict) or not all(
        SPEC.fullmatch(k) and isinstance(v, str) and HASH.fullmatch(v) for k, v in entries.items()
    ):
        raise ValueError("invalid registry index")
    return entries


def validate(value, spec):
    if not isinstance(value, dict) or set(value) != {"manifest", "sources"}:
        raise ValueError(f"{spec}: malformed package")
    data, sources = value["manifest"], value["sources"]
    if not isinstance(data, dict) or set(data) != {"name", "version", "dependencies"}:
        raise ValueError(f"{spec}: invalid manifest")
    if not SPEC.fullmatch(spec) or [data["name"], data["version"]] != spec.split("@"):
        raise ValueError(f"{spec}: registry name or version mismatch")
    deps = data["dependencies"]
    if not isinstance(deps, dict) or not all(isinstance(v, str) and
            ((v == "std:" + k and re.fullmatch("[a-z][a-z0-9_-]*", k)) or
             (v.startswith("pkg:") and SPEC.fullmatch(k + "@" + v[4:]))) for k, v in deps.items()):
        raise ValueError(f"{spec}: registry dependencies must be exact versions or standard libraries")
    if not isinstance(sources, list) or not 1 <= len(sources) <= 512 or not all(isinstance(x, str) for x in sources):
        raise ValueError(f"{spec}: expected 1 to 512 source files")
    if len(encode(value)) > MAX_BYTES:
        raise ValueError(f"{spec}: package exceeds 8 MiB")


def publish(data, sources, output, *, quiet=False):
    spec = f"{data['name']}@{data['version']}"
    value = dict(manifest=data, sources=sources)
    validate(value, spec)
    blob = encode(value)
    sha = digest(blob)
    output.mkdir(parents=True, exist_ok=True)
    idx = output / "index.json"
    entries = index(str(output)) if idx.exists() else {}
    if entries.get(spec, sha) != sha:
        raise ValueError(f"{spec} already exists with different contents; bump the version")
    dest = output / (sha + ".json")
    if dest.exists():
        if dest.read_bytes() != blob:
            raise ValueError("registry content mismatch")
    else:
        with dest.open("xb") as file:
            file.write(blob)
    entries[spec] = sha
    with tempfile.NamedTemporaryFile(dir=output, delete=False) as file:
        file.write(encode(entries))
    os.chmod(file.name, 0o644)
    os.replace(file.name, idx)
    if not quiet:
        print(f"Staged {spec} in {output} ({sha})")


class Registry:
    def __init__(self, root, base=None, *, locked=False):
        self.cache = root / ".ai-cache"
        self.base = base
        self.entries = None
        self.locked = locked
        lock = root / "ai.lock"
        self.pins = {}
        if lock.is_file():
            saved = json.loads(lock.read_text(encoding="utf-8"))
            if not isinstance(saved, dict) or not isinstance(saved.get("packages"), dict):
                raise ValueError(f"{lock}: invalid lock")
            self.pins = saved["packages"]
        self.loaded = {}

    def get(self, name, version):
        spec = name + "@" + version
        if not SPEC.fullmatch(spec):
            raise ValueError("expected name@MAJOR.MINOR.PATCH")
        if spec in self.loaded:
            return self.loaded[spec]
        if len(self.loaded) >= 128:
            raise ValueError("too many registry dependencies")
        pin = self.pins.get(name)
        sha = pin.get("sha256") if isinstance(pin, dict) and pin.get("version") == version else None
        if sha is None:
            if self.locked or not self.base:
                raise ValueError(f"{spec}: missing lock entry; run 'ai lock --registry URL'")
            if self.entries is None:
                self.entries = index(self.base)
            sha = self.entries.get(spec)
        if not isinstance(sha, str) or not HASH.fullmatch(sha):
            raise ValueError(f"{spec}: missing or invalid package hash")
        folder = self.cache / sha
        if self.cache.is_symlink() or folder.is_symlink():
            raise ValueError("invalid registry cache symlink")
        if not folder.exists():
            if not self.base:
                raise ValueError(f"{spec}: missing from cache; run 'ai fetch --registry URL'")
            blob = read(self.base, sha + ".json")
            if digest(blob) != sha:
                raise ValueError(f"{spec}: registry checksum mismatch")
            value = json.loads(blob)
            validate(value, spec)
            if encode(value) != blob:
                raise ValueError(f"{spec}: non-canonical package")
            self.cache.mkdir(exist_ok=True)
            with tempfile.TemporaryDirectory(dir=self.cache) as temp:
                stage = Path(temp) / "pkg"
                stage.mkdir()
                (stage / "ai.json").write_bytes(encode(value["manifest"]))
                for i, text in enumerate(value["sources"]):
                    (stage / f"source-{i:03}.ai").write_bytes(text.encode())
                stage.rename(folder)
        paths = sorted(folder.iterdir())
        names = ["ai.json", *(f"source-{i:03}.ai" for i in range(len(paths) - 1))]
        if ([p.name for p in paths] != names or any(p.is_symlink() or not p.is_file() for p in paths)):
            raise ValueError(f"{spec}: invalid cache layout")
        data = json.loads(paths[0].read_bytes())
        sources = [(p, p.read_bytes().decode()) for p in paths[1:]]
        value = dict(manifest=data, sources=[s for _, s in sources])
        if digest(encode(value)) != sha:
            raise ValueError(f"{spec}: cached package checksum mismatch")
        validate(value, spec)
        self.loaded[spec] = folder, data, sources, sha
        return self.loaded[spec]
