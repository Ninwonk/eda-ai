from __future__ import annotations

import json
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[3]
MANIFEST_PATH = ROOT / "release-manifest.json"


def load_release_manifest() -> dict[str, Any]:
    return json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))


_MANIFEST = load_release_manifest()

PROJECT_VERSION: str = str(_MANIFEST["project_version"])
RELEASE_CHANNEL: str = str(_MANIFEST["release_channel"])
RELEASE_TAG: str = str(_MANIFEST["release_tag"])
SMOKE_SCHEMA_VERSION: str = str(_MANIFEST["smoke_schema_version"])
SDK_CONTRACT_VERSION: str = str(_MANIFEST["sdk_contract_version"])
