"""Build the reviewed, read-only registry with canonical LF source text."""
import argparse
from pathlib import Path

from ai import Project
from checking import check
from interpreter import test
from language import Program
import packages
import registry


ROOT = Path(__file__).resolve().parents[1]
PACKAGES = {name: ROOT / "stdlib/packages" / name
            for name in (ROOT / "stdlib/packages.txt").read_text().split()}
PACKAGES["orders"] = ROOT / "samples/orders"
PACKAGES["inventory"] = ROOT / "samples/inventory"


def build(output, *, quiet=False):
    for name, directory in PACKAGES.items():
        data = packages.manifest(directory)
        if data["name"] != name or data["dependencies"]:
            raise ValueError(f"expected a self-contained package: {name}")
        source = directory / (name + ".ai")
        text = source.read_text(encoding="utf-8")
        project = Project([(source, text)])
        if name not in project.modules or not test(check(Program(project))):
            raise ValueError(f"expected module {name} with tests")
        registry.publish(data, [text], output, quiet=quiet)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("output", type=Path, default=ROOT / "dist/registry", nargs="?")
    build(cli.parse_args().output)
