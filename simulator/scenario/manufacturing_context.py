"""Manufacturing context for Phase 4 scenario richness.

Provides lot, carrier, wafer, die, job, recipe, and step context fields
that are attached to generated records as attributes.  These follow the
data-contract requirement that high-cardinality context is stored as
record attributes and are labeled as simulator scenario context when not
backed by a SEMI standard object model.
"""

from __future__ import annotations

from dataclasses import dataclass, field, asdict


@dataclass
class ManufacturingContext:
    """Mutable manufacturing context for a running scenario.

    All fields are optional; absent fields are omitted from record attributes.
    """

    lot_id: str | None = None
    carrier_id: str | None = None
    slot_id: str | None = None
    wafer_id: str | None = None
    substrate_id: str | None = None
    die_id: str | None = None
    job_id: str | None = None
    recipe_id: str | None = None
    step_id: str | None = None

    @classmethod
    def from_dict(cls, data: dict[str, object]) -> "ManufacturingContext":
        """Build from a plain dict (e.g. from YAML). Ignores unknown keys."""
        known = {f.name for f in cls.__dataclass_fields__.values()}  # type: ignore[attr-defined]
        return cls(**{k: v for k, v in data.items() if k in known}) # type: ignore

    def as_attributes(self) -> dict[str, object]:
        """Return a dict of non-None fields suitable for record attributes."""
        result: dict[str, object] = {}
        for key, value in asdict(self).items():
            if value is not None:
                result[f"mfg_{key}"] = value
        # Mark as simulator scenario context, not standard SEMI fields
        if result:
            result["mfg_context_profile"] = "simulator_extended"
        return result

    def update(self, updates: dict[str, object]) -> None:
        """Apply field updates from a dict (scenario timeline action)."""
        for key, value in updates.items():
            if hasattr(self, key):
                setattr(self, key, value)
