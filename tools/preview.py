"""Serve the project website locally using the reference interpreter."""
import argparse

from ai import Project
from checking import check
from language import Program
from server_host import make_server
from tools.pack_jit import ASSETS, ROOT


def preview(port):
    files = sorted((ROOT / "website").glob("*.ai"))
    project = Project((file, file.read_text(encoding="utf-8")) for file in files)
    assets = {"/assets/" + name: ROOT / path for name, path in ASSETS.items()}
    return make_server(check(Program(project)), "site::handle", port, None, assets=assets)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--port", type=int, default=8080)
    with preview(cli.parse_args().port) as server:
        print(f"http://127.0.0.1:{server.server_port}/", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
