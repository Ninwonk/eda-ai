"""Smoke-mode dependency guard used by demo entrypoints."""

from __future__ import annotations

from importlib import util


_SMOKE_REQUIREMENTS: tuple[tuple[str, str], ...] = (
    ("grpc", "grpcio"),
    ("grpc_tools", "grpcio-tools"),
    ("yaml", "PyYAML"),
)


class MissingSmokeDependenciesError(RuntimeError):
    """Raised when `--smoke` mode is requested without required runtime deps."""


def require_smoke_dependencies(
    *,
    context: str,
    extra_requirements: tuple[tuple[str, str], ...] = (),
) -> None:
    """Ensure smoke dependencies are importable, else fail with remediation steps."""

    missing: list[str] = []
    requirements = _SMOKE_REQUIREMENTS + extra_requirements
    for module, package in requirements:
        if util.find_spec(module) is None:
            missing.append(package)

    if not missing:
        return

    unique_missing = sorted(set(missing))
    packages = ", ".join(unique_missing)
    raise MissingSmokeDependenciesError(
        f"[{context}] --smoke requires missing dependencies: {packages}. "
        "Run one of:\n"
        "  - uv sync --dev\n"
        f"  - pip install {' '.join(unique_missing)}"
    )
