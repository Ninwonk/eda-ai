from __future__ import annotations

import re
import subprocess
import sys
import tomllib
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
README = ROOT / "README.md"
ALPHA = ROOT / "ALPHA.md"


def _read_text(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def _project_version() -> str:
    with (ROOT / "pyproject.toml").open("rb") as f:
        return str(tomllib.load(f)["project"]["version"])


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


def _run_check() -> None:
    readme_text = _read_text(README)
    alpha_text = _read_text(ALPHA)

    _assert_alpha_status(readme_text, "README.md")
    _assert_alpha_status(alpha_text, "ALPHA.md")

    expected_version = _project_version()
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


def main() -> int:
    _run_check()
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
