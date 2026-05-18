from __future__ import annotations

import subprocess
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
PROTO_DIR = ROOT / "protos"
OUT_DIR = PROTO_DIR / "generated"


def main() -> int:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    proto_files = sorted(str(path) for path in PROTO_DIR.glob("*.proto"))
    if not proto_files:
        raise SystemExit("no proto files found")

    cmd = [
        sys.executable,
        "-m",
        "grpc_tools.protoc",
        f"-I{PROTO_DIR}",
        f"--python_out={OUT_DIR}",
        f"--pyi_out={OUT_DIR}",
        f"--grpc_python_out={OUT_DIR}",
        *proto_files,
    ]
    return subprocess.call(cmd, cwd=ROOT)


if __name__ == "__main__":
    raise SystemExit(main())
