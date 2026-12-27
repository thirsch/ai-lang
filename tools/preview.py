"""Serve the project website locally with the interpreter or the VM."""
import argparse

from ai import Project
from checking import check
from language import Program
from server_host import make_server
from tools.pack_jit import ASSETS, ROOT


def preview(port, *, vm=False):
    files = sorted((ROOT / "website").glob("*.ai"))
    project = Project((file, file.read_text(encoding="utf-8")) for file in files)
    assets = {"/assets/" + name: ROOT / path for name, path in ASSETS.items()}
    program = check(Program(project))
    if vm:
        from ai_compiler import compile_program
        from vm import image
        program = image(compile_program(program, "site::handle"))
    return make_server(program, "site::handle", port, None, assets=assets)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--port", type=int, default=8080)
    cli.add_argument("--vm", action="store_true")
    args = cli.parse_args()
    with preview(args.port, vm=args.vm) as server:
        print(f"http://127.0.0.1:{server.server_port}/", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
