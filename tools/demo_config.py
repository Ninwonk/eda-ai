from __future__ import annotations

from copy import deepcopy
from pathlib import Path
from typing import Any

import yaml

from simulator.config.profiles import SecurityProfileConfig


DEFAULT_SCENARIO_SEED = 42
DEFAULT_SCENARIO_ID = "scenario-001"
DEFAULT_CONFIG_FILE = Path("config") / "local_dev.yaml"
DEFAULT_DEMO_CONFIG_PATH = DEFAULT_CONFIG_FILE


DEFAULT_DEMO_CONFIG: dict[str, Any] = {
    # Timezone the MCP adapter renders tool-result timestamps in. "local"
    # follows the machine running the service, which is what an operator
    # watching the simulator UI expects. Storage and gRPC stay UTC either way;
    # EDA_MCP_DISPLAY_TIMEZONE overrides this.
    "display_timezone": "local",
    "meta": {
        "name": "local_dev",
        "seed": DEFAULT_SCENARIO_SEED,
    },
    "simulator": {
        "host": "127.0.0.1",
        # Bind address for the diagnostics web UI. None follows "host"; set it
        # to 0.0.0.0 to publish the UI on the LAN while gRPC stays on loopback.
        "web_host": None,
        "grpc_port": 50051,
        "web_port": 51080,
        "security_profile": "local_dev",
        "insecure_grpc": True,
        "tls_enabled": False,
        "mtls_enabled": False,
        "server_certificate_path": None,
        "server_private_key_path": None,
        "client_ca_path": None,
        "allow_nonlocal_local_dev": False,
        "scenario_library": "simulator/scenarios",
        "scenario_id": DEFAULT_SCENARIO_ID,
        "scenario_seed": DEFAULT_SCENARIO_SEED,
        "auto_start_scenario": True,
        # Replay the scenario timeline instead of stopping at duration_seconds.
        # The reference scenarios are minutes long; a demo left running for a day
        # needs this on or it goes quiet after the first pass.
        "scenario_loop": False,
    },
    "sdk_demo": {
        "host": "127.0.0.1",
        "web_port": 52080,
        "grpc_host": "127.0.0.1",
        "grpc_port": 50051,
        "consumer_port": 50100,
        "principal_id": "phase1-sdk",
        "password": "phase1-secret",
        "compatibility_profile": "local_dev",
    },
    "mcp_demo": {
        "host": "127.0.0.1",
        "web_port": 53080,
        "grpc_host": "127.0.0.1",
        "grpc_port": 50051,
        "principal_id": "phase1-sdk",
        "password": "phase1-secret",
        "compatibility_profile": "local_dev",
    },
    "smoke": {
        "min_data_records": 10,
        "min_events": 1,
        "min_exceptions": 1,
        "timeout_seconds": 8.0,
        "sampling_interval_seconds": 0.05,
    },
}



def _read_yaml(path: Path) -> dict[str, Any]:
    if not path.exists():
        raise FileNotFoundError(f"Demo config file not found: {path}")
    raw = path.read_text(encoding="utf-8")
    parsed = yaml.safe_load(raw) or {}
    if not isinstance(parsed, dict):
        raise TypeError("Demo config must be a YAML mapping")
    return parsed


def _deep_merge(base: dict[str, Any], override: dict[str, Any]) -> dict[str, Any]:
    for key, value in override.items():
        if isinstance(value, dict) and isinstance(base.get(key), dict):
            base[key] = _deep_merge(dict(base[key]), value)
        else:
            base[key] = value
    return base


def load_demo_config(config_path: str | Path | None = None) -> dict[str, Any]:
    """Load demo config and fill missing values from sensible defaults."""
    config_file = Path(config_path) if config_path else DEFAULT_CONFIG_FILE
    config = deepcopy(DEFAULT_DEMO_CONFIG)
    if config_file.exists():
        config = _deep_merge(config, _read_yaml(config_file))
    return config


def resolve_simulator_profile(cfg: dict[str, Any]) -> SecurityProfileConfig:
    simulator = cfg.get("simulator", {})
    if not isinstance(simulator, dict):
        raise TypeError("simulator config must be a mapping")

    return SecurityProfileConfig(
        profile=str(simulator.get("security_profile", "local_dev")),
        bind_host=str(simulator.get("host", "127.0.0.1")),
        insecure_grpc=bool(simulator.get("insecure_grpc", True)),
        tls_enabled=bool(simulator.get("tls_enabled", False)),
        mtls_enabled=bool(simulator.get("mtls_enabled", False)),
        server_certificate_path=simulator.get("server_certificate_path"),
        server_private_key_path=simulator.get("server_private_key_path"),
        client_ca_path=simulator.get("client_ca_path"),
        allow_nonlocal_local_dev=bool(simulator.get("allow_nonlocal_local_dev", False)),
    )


def resolve_demo_seed(cfg: dict[str, Any], *parts: str) -> int:
    """Resolve a config value path and coerce it to int when possible."""
    current: Any = cfg
    for key in parts:
        if not isinstance(current, dict):
            return DEFAULT_SCENARIO_SEED
        current = current.get(key)
    if isinstance(current, int):
        return current
    if isinstance(current, str):
        try:
            return int(current)
        except ValueError:
            return DEFAULT_SCENARIO_SEED
    return DEFAULT_SCENARIO_SEED


def get_seed(cfg: dict[str, Any], key_path: str) -> int:
    return resolve_demo_seed(cfg, *key_path.split("."))
