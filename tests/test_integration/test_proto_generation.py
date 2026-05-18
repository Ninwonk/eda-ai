from __future__ import annotations

import importlib
import sys
from pathlib import Path


def test_generated_proto_modules_import() -> None:
    generated_dir = Path(__file__).resolve().parents[2] / "protos" / "generated"
    sys.path.insert(0, str(generated_dir))
    try:
        for module_name in (
            "semi_e120_02_1225_pb2",
            "semi_e125_02_1225_pb2",
            "semi_e132_02_1225_pb2",
            "semi_e134_02_1225_pb2",
            "semi_e179_1225_pb2",
        ):
            assert importlib.import_module(module_name)
    finally:
        sys.path.remove(str(generated_dir))
