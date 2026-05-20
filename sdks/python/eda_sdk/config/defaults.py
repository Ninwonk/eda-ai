DEFAULT_EQUIPMENT_NAME: str = "HB-C2W-9000-A"
DEFAULT_PRINCIPAL_ID: str = "phase1-sdk"
DEFAULT_PASSWORD: str = "phase1-secret"
DEFAULT_PLAN_NAME: str = "Phase1DefaultCollection"
DEFAULT_PARAMETERS: tuple[str, ...] = (
    "BondForce",
    "HeadTemperature",
    "AlignmentAccuracy",
    "ParticleCount_Surface",
)

__all__ = [
    "DEFAULT_EQUIPMENT_NAME",
    "DEFAULT_PARAMETERS",
    "DEFAULT_PASSWORD",
    "DEFAULT_PLAN_NAME",
    "DEFAULT_PRINCIPAL_ID",
]
