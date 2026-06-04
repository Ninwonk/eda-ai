from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from pathlib import Path
import tomllib

ROOT = Path(__file__).resolve().parents[1]
for path in (ROOT, ROOT / "sdks" / "python", ROOT / "mcp-server", ROOT / "tools"):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))

from tools.demo_config import load_demo_config
README = ROOT / "README.md"
ALPHA = ROOT / "ALPHA.md"
TLS_DEMO_CONFIG = ROOT / "config" / "simulator_tls_demo.yaml"
RELEASE_MANIFEST = ROOT / "release-manifest.json"
CONTRACT_MANIFEST = ROOT / "sdks" / "contract" / "manifest.json"


def _read_text(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def _project_version() -> str:
    with (ROOT / "pyproject.toml").open("rb") as f:
        return str(tomllib.load(f)["project"]["version"])


def _release_manifest() -> dict[str, str]:
    payload = json.loads(RELEASE_MANIFEST.read_text(encoding="utf-8"))
    required = {
        "project_version",
        "release_channel",
        "release_tag",
        "smoke_schema_version",
        "sdk_contract_version",
    }
    missing = sorted(required - set(payload))
    if missing:
        raise SystemExit(f"release-manifest.json missing required fields: {', '.join(missing)}")
    return {key: str(payload[key]) for key in required}


def _extract_version(text: str, default: str | None = None) -> str | None:
    match = re.search(r"alpha[- ]+version[:\s]+([0-9]+\.[0-9]+\.[0-9]+)", text, flags=re.IGNORECASE)
    if match:
        return match.group(1)
    if default:
        return default
    return None


def _assert_alpha_status(text: str, name: str) -> None:
    if "alpha candidate" not in text.lower():
        raise SystemExit(f"{name} missing expected status phrase: 'Alpha candidate'")


def _assert_no_production_ready_claims(text: str, name: str) -> None:
    lines = text.splitlines()
    banned_patterns = (
        r"production[- ]+ready",
        r"production[- ]+grade",
        r"production[- ]+boundary",
        r"production[- ]+baseline",
        r"production[- ]+deployment",
    )
    negation_markers = (
        "should not",
        "not yet",
        "not be",
        "not a ",
        "not an ",
        "not for",
        "is not",
        "non-scope",
        "not in alpha",
        "without",
        "do not",
        "don't",
        "must not",
        "cannot",
    )
    for line in lines:
        lowered = line.lower()
        if any(marker in lowered for marker in negation_markers):
            continue
        for pattern in banned_patterns:
            if re.search(pattern, lowered):
                raise SystemExit(
                    f"{name} contains an unsupported production claim: {line.strip()}"
                )


def _collect_tls_demo_warnings() -> list[str]:
    warnings: list[str] = []
    if not TLS_DEMO_CONFIG.exists():
        warnings.append(f"{TLS_DEMO_CONFIG.relative_to(ROOT)} not found.")
        return warnings
    payload = load_demo_config(TLS_DEMO_CONFIG)
    if not isinstance(payload, dict):
        warnings.append(f"{TLS_DEMO_CONFIG.name} is malformed; expected mapping.")
        return warnings

    simulator = payload.get("simulator", {})
    if not isinstance(simulator, dict):
        warnings.append(f"{TLS_DEMO_CONFIG.name} missing simulator section.")
        return warnings

    if simulator.get("insecure_grpc", True):
        warnings.append(
            f"{TLS_DEMO_CONFIG.name} sets insecure_grpc=true; cannot validate TLS path."
        )
        return warnings

    if not bool(simulator.get("tls_enabled", False)):
        warnings.append(
            f"{TLS_DEMO_CONFIG.name} sets tls_enabled=false; expected TLS demo path."
        )
        return warnings

    cert_paths = (
        (simulator.get("server_certificate_path"), "server certificate"),
        (simulator.get("server_private_key_path"), "server private key"),
        (simulator.get("client_ca_path"), "client CA certificate"),
    )
    for rel_path, label in cert_paths:
        if not rel_path:
            warnings.append(f"TLS demo config missing {label}.")
            continue
        candidate = Path(str(rel_path))
        if not candidate.is_absolute():
            candidate = ROOT / candidate
        if not candidate.exists():
            warnings.append(f"TLS demo file not found for {label}: {candidate}")

    if not any("TLS demo file not found" in warning or "missing" in warning for warning in warnings):
        warnings.append("TLS demo files exist for the configured paths.")
    return warnings


def _run_check() -> None:
    readme_text = _read_text(README)
    alpha_text = _read_text(ALPHA)
    manifest = _release_manifest()

    _assert_alpha_status(readme_text, "README.md")
    _assert_alpha_status(alpha_text, "ALPHA.md")
    _assert_no_production_ready_claims(readme_text, "README.md")
    _assert_no_production_ready_claims(alpha_text, "ALPHA.md")

    expected_version = manifest["project_version"]
    pyproject_version = _project_version()
    if pyproject_version != expected_version:
        raise SystemExit(
            f"pyproject.toml version mismatch: {pyproject_version} "
            f"(expected manifest project_version {expected_version})"
        )

    readme_version = _extract_version(readme_text, default=None)
    alpha_version = _extract_version(alpha_text, default=None)

    if not readme_version or not alpha_version:
        raise SystemExit(
            "README.md and ALPHA.md must each contain an explicit 'alpha version: X.Y.Z' line."
        )

    for name, value in {"README.md": readme_version, "ALPHA.md": alpha_version}.items():
        if value != expected_version:
            raise SystemExit(f"{name} version mismatch: {value} (expected {expected_version})")

    if readme_version != alpha_version:
        raise SystemExit(
            f"README/ALPHA version mismatch: README={readme_version}, ALPHA={alpha_version}"
        )

    from eda_sdk.contract import SDK_PACKAGE_VERSION, ALPHA_API_SURFACE_VERSION
    from eda_sdk.version import RELEASE_TAG, SMOKE_SCHEMA_VERSION

    if SDK_PACKAGE_VERSION != expected_version:
        raise SystemExit(
            f"SDK contract version mismatch: {SDK_PACKAGE_VERSION} "
            f"(expected {expected_version})"
        )
    if ALPHA_API_SURFACE_VERSION != manifest["sdk_contract_version"]:
        raise SystemExit(
            f"SDK API contract mismatch: {ALPHA_API_SURFACE_VERSION} "
            f"(expected {manifest['sdk_contract_version']})"
        )
    if SMOKE_SCHEMA_VERSION != manifest["smoke_schema_version"]:
        raise SystemExit(
            f"smoke schema mismatch: {SMOKE_SCHEMA_VERSION} "
            f"(expected {manifest['smoke_schema_version']})"
        )
    if RELEASE_TAG != manifest["release_tag"]:
        raise SystemExit(
            f"release tag mismatch: {RELEASE_TAG} (expected {manifest['release_tag']})"
        )

    contract_manifest = json.loads(CONTRACT_MANIFEST.read_text(encoding="utf-8"))
    for key in (
        "project_version",
        "release_tag",
        "sdk_contract_version",
        "smoke_schema_version",
    ):
        if str(contract_manifest.get(key)) != manifest[key]:
            raise SystemExit(
                f"sdks/contract/manifest.json {key} mismatch: "
                f"{contract_manifest.get(key)!r} (expected {manifest[key]!r})"
            )

    github_ref_type = os.environ.get("GITHUB_REF_TYPE")
    github_ref_name = os.environ.get("GITHUB_REF_NAME")
    if github_ref_type == "tag" and github_ref_name != manifest["release_tag"]:
        raise SystemExit(
            f"tag build ref mismatch: GITHUB_REF_NAME={github_ref_name!r} "
            f"(expected {manifest['release_tag']!r})"
        )


def _print_alpha_warnings() -> None:
    warnings = _collect_tls_demo_warnings()
    if warnings:
        print("Alpha gate warnings:")
        for warning in warnings:
            print(f"- {warning}")


def main() -> int:
    _run_check()
    _print_alpha_warnings()
    result = subprocess.run(
        [sys.executable, "tools/generate_proto.py"],
        cwd=ROOT,
        check=False,
    )
    if result.returncode != 0:
        return result.returncode
    generated_clean = subprocess.run(
        ["git", "diff", "--quiet", "--", "protos/generated"],
        cwd=ROOT,
        check=False,
    ).returncode
    if generated_clean != 0:
        raise SystemExit(
            "generated proto outputs are out of date; run `uv run python tools/generate_proto.py`"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
