"""Offline path dependencies, bundled libraries and deterministic package locks."""

import hashlib
import json
import os
from pathlib import Path
import re
import tempfile
import registry


LIBRARY = Path(__file__).resolve().parent / "stdlib/packages"
NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]*")


def manifest(directory):
    path = directory / "ai.json"
    if path.is_symlink() or not path.is_file():
        raise ValueError(f"{path}: expected a regular package manifest")
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict) or set(data) != {"name", "version", "dependencies"}:
        raise ValueError(f"{path}: expected name, version and dependencies")
    if not isinstance(data["name"], str) or not NAME.fullmatch(data["name"]):
        raise ValueError(f"{path}: invalid package name")
    if not isinstance(data["version"], str) or not re.fullmatch(r"\d+\.\d+\.\d+", data["version"]):
        raise ValueError(f"{path}: expected a MAJOR.MINOR.PATCH version")
    deps = data["dependencies"]
    if not isinstance(deps, dict) or not all(NAME.fullmatch(k) and isinstance(v, str) and v
                                             for k, v in deps.items()):
        raise ValueError(f"{path}: invalid dependencies")
    return data


def write(path, data):
    text = json.dumps(data, indent=2, sort_keys=True) + "\n"
    with tempfile.NamedTemporaryFile(dir=path.parent, mode="w", encoding="utf-8", delete=False) as out:
        temp = Path(out.name)
        out.write(text)
    try:
        os.replace(temp, path)
    finally:
        temp.unlink(missing_ok=True)


def init(directory):
    name = re.sub(r"[^A-Za-z0-9_.-]", "-", directory.resolve().name).lstrip("_.-") or "app"
    write(directory / "ai.json", dict(name=name, version="0.1.0", dependencies={}))


def files(source, package=False):
    if source.is_file():
        return [source]
    found = []
    for folder, dirs, names in os.walk(source):
        dirs[:] = [d for d in dirs if d not in (".git", ".venv", "node_modules", ".ai-cache")]
        if package:
            dirs[:] = [d for d in dirs if d not in ("build", "dist") and
                       not (Path(folder) / d / "ai.json").exists()]
        for name in names:
            if name.endswith(".ai"):
                path = Path(folder, name)
                if path.is_symlink():
                    raise ValueError(f"{path}: unexpected symlink")
                found.append(path)
    return sorted(found)


def target(directory, value):
    if value.startswith("std:"):
        if not NAME.fullmatch(value[4:]):
            raise ValueError(f"invalid library {value}")
        return LIBRARY / value[4:]
    if Path(value).is_absolute() or "://" in value:
        raise ValueError("dependencies must be relative paths or std: names")
    return (directory / value).resolve()


def resolve(root, data, base=None, *, locked=False):
    """Hash the same source snapshots subsequently passed to the parser."""
    seen, active, packages, sources = {}, set(), {}, []
    remote = registry.Registry(root, base, locked=locked)

    def visit(directory, package, snapshot=None, sha=None):
        name = package["name"]
        if name in active:
            raise ValueError(f"dependency cycle at {name}")
        if name in seen:
            if seen[name] != directory:
                raise ValueError(f"conflicting paths for package {name}")
            return
        seen[name] = directory
        active.add(name)
        hashes = {}
        if snapshot is None:
            snapshot = [(p, p.read_bytes().decode("utf-8")) for p in files(directory, package=True)]
        for path, text in snapshot:
            hashes[path.relative_to(directory).as_posix()] = hashlib.sha256(text.encode()).hexdigest()
            sources.append((path, text))
        if directory != root:
            if not hashes:
                raise ValueError(f"{name}: no .ai files found")
            packages[name] = dict(version=package["version"], dependencies=package["dependencies"], files=hashes)
            if sha:
                packages[name]["sha256"] = sha
        for dep, value in sorted(package["dependencies"].items()):
            if value.startswith("pkg:"):
                visit(*remote.get(dep, value[4:]))
                continue
            child = target(directory, value)
            info = manifest(child)
            if info["name"] != dep:
                raise ValueError(f"expected package {dep}, found {info['name']}")
            visit(child, info)
        active.remove(name)

    visit(root, data)
    return sources, dict(format=1, dependencies=data["dependencies"], packages=packages)


def sources(source):
    if not source.is_dir() or not (source / "ai.json").exists():
        return [(p, p.read_bytes().decode("utf-8")) for p in files(source)]
    data = manifest(source)
    items, expected = resolve(source, data)
    lock = source / "ai.lock"
    if expected["packages"] or lock.exists():
        if not lock.is_file() or json.loads(lock.read_text(encoding="utf-8")) != expected:
            raise ValueError(f"{lock}: dependencies changed; review them and run 'ai lock'")
    return items


def change(root, command, argument=None, base=None):
    data = manifest(root)
    deps = data["dependencies"]
    if command == "add":
        versioned = registry.SPEC.fullmatch(argument)
        if versioned:
            name, version = versioned.groups()
            argument = "pkg:" + version
        else:
            name = manifest(target(root, argument))["name"]
        if name in deps and deps[name] != argument and not (versioned and deps[name].startswith("pkg:")):
            raise ValueError(f"{name} already points to {deps[name]}")
        deps[name] = argument
    elif command == "remove":
        if argument not in deps:
            raise ValueError(f"unknown dependency {argument}")
        del deps[argument]
    _, lock = resolve(root, data, base, locked=command == "fetch")
    if command == "fetch":
        saved = root / "ai.lock"
        if not saved.is_file() or json.loads(saved.read_bytes()) != lock:
            raise ValueError("dependencies changed; review them before updating ai.lock")
        print(f"Verified {len(lock['packages'])} dependencies")
        return
    if command != "lock":
        write(root / "ai.json", data)
    write(root / "ai.lock", lock)
    print(f"Locked {len(lock['packages'])} dependencies")


def vendor(project, output):
    output.mkdir(parents=True, exist_ok=False)
    for module, (_, text) in project.sources.items():
        if module != "server":
            (output / f"{module}.ai").write_text(text, encoding="utf-8")
    print(f"Exported sources to {output}")
