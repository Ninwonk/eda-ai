import argparse
import sys
from pathlib import Path

_ROOT = Path(__file__).resolve().parent
for _p in (_ROOT / "sdks" / "python",):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

from tools.demo_config import DEFAULT_DEMO_CONFIG_PATH, load_demo_config
from web.server import SdkWebServer


def _sdk_demo_config_value(cfg: dict, *parts):
    current = cfg
    for key in parts:
        if not isinstance(current, dict):
            return None
        current = current.get(key)
    return current


def main() -> None:
    parser = argparse.ArgumentParser(description="Run the SDK explorer demo.")
    parser.add_argument(
        "--config",
        default=str(DEFAULT_DEMO_CONFIG_PATH),
        help="Demo config file path.",
    )
    args = parser.parse_args()

    cfg = load_demo_config(args.config)
    sdk_cfg = _sdk_demo_config_value(cfg, "sdk_demo") or {}
    host = str(sdk_cfg.get("host", "127.0.0.1"))
    port = int(sdk_cfg.get("web_port", 52080))
    grpc_host = str(sdk_cfg.get("grpc_host", "127.0.0.1"))
    grpc_port = int(sdk_cfg.get("grpc_port", 50051))
    compatibility_profile = str(sdk_cfg.get("compatibility_profile", "local_dev"))

    print(
        "[sdk_demo] configuration: "
        f"host={host}, web_port={port}, grpc={grpc_host}:{grpc_port}, "
        f"profile={compatibility_profile}"
    )
    SdkWebServer(host=host, port=port).start()
    input(f"SDK data explorer is running. Open http://{host}:{port}")


if __name__ == "__main__":
    main()
