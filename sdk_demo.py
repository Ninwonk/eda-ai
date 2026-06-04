import argparse
import asyncio
import json
import sys
from pathlib import Path

_ROOT = Path(__file__).resolve().parent
for _p in (_ROOT / "sdks" / "python",):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

from tools.smoke_dependency_check import MissingSmokeDependenciesError, require_smoke_dependencies
from tools.demo_config import DEFAULT_DEMO_CONFIG_PATH, load_demo_config
from tools.port_check import PortBinding, ensure_ports_available
from web.server import SdkWebServer


def _sdk_demo_config_value(cfg: dict, *parts):
    current = cfg
    for key in parts:
        if not isinstance(current, dict):
            return None
        current = current.get(key)
    return current


def _run_smoke(config_path: str) -> None:
    try:
        require_smoke_dependencies(context="sdk_demo.py")
    except MissingSmokeDependenciesError as exc:
        print(exc)
        raise SystemExit(1)

    cfg = load_demo_config(config_path)
    smoke_cfg = cfg.get("smoke", {})
    if not isinstance(smoke_cfg, dict):
        smoke_cfg = {}

    from tools.alpha_smoke import run_smoke

    report = asyncio.run(
        run_smoke(
            config_path=config_path,
            min_data_records=int(smoke_cfg.get("min_data_records", 10)),
            min_event_records=int(smoke_cfg.get("min_events", 1)),
            min_exception_records=int(smoke_cfg.get("min_exceptions", 1)),
            timeout_seconds=float(smoke_cfg.get("timeout_seconds", 8.0)),
            sampling_interval_seconds=float(smoke_cfg.get("sampling_interval_seconds", 0.05)),
        )
    )
    print(json.dumps(report, indent=2, sort_keys=True))
    if report["status"] != "pass":
        raise SystemExit(1)


def main() -> None:
    parser = argparse.ArgumentParser(description="Run the SDK explorer demo.")
    parser.add_argument(
        "--config",
        default=str(DEFAULT_DEMO_CONFIG_PATH),
        help="Demo config file path.",
    )
    parser.add_argument(
        "--smoke",
        action="store_true",
        help="Run smoke check and exit.",
    )
    args = parser.parse_args()

    cfg = load_demo_config(args.config)
    sdk_cfg = _sdk_demo_config_value(cfg, "sdk_demo") or {}
    host = str(sdk_cfg.get("host", "127.0.0.1"))
    port = int(sdk_cfg.get("web_port", 52080))
    grpc_host = str(sdk_cfg.get("grpc_host", "127.0.0.1"))
    grpc_port = int(sdk_cfg.get("grpc_port", 50051))
    consumer_host = str(sdk_cfg.get("consumer_host", "127.0.0.1"))
    consumer_port = int(sdk_cfg.get("consumer_port", 50100))
    compatibility_profile = str(sdk_cfg.get("compatibility_profile", "local_dev"))
    if args.smoke:
        _run_smoke(args.config)
        return

    ensure_ports_available(
        (
            PortBinding("SDK web", host, port),
            PortBinding("SDK consumer", consumer_host, consumer_port),
        ),
        context="SDK demo",
        config_path=args.config,
    )

    print(
        "[sdk_demo] configuration: "
        f"host={host}, web_port={port}, grpc={grpc_host}:{grpc_port}, "
        f"profile={compatibility_profile}"
    )
    SdkWebServer(host=host, port=port).start()
    input(f"SDK data explorer is running. Open http://{host}:{port}")


if __name__ == "__main__":
    main()
