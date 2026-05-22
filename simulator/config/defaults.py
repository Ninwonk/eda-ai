DEFAULT_EQUIPMENT_NAME = "HB-C2W-9000-A"
DEFAULT_PLAN_NAME = "Phase1DefaultCollection"
DEFAULT_PARAMETERS = (
    "BondForce",
    "HeadTemperature",
    "AlignmentAccuracy",
    "ParticleCountSurface",
)

DEFAULT_PRINCIPAL_ID = "phase1-sdk"
DEFAULT_PASSWORD = "phase1-secret"

SDK_PRIVILEGES = frozenset(
    {
        "session.establish",
        "session.close.self",
        "metadata.read",
        "dcp.define",
        "dcp.activate",
        "dcp.deactivate",
        "dcp.delete",
        "dcp.read",
        "data.read.current",
        "objtype.read",
        "security.read",
    }
)
