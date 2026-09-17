"""Shared bootstrap for every MCP transport.

Builds the one thing both entrypoints need: an ``EdaMcpAdapter`` backed by a
connected SDK. The stdio server runs one of these per client process; the HTTP
service runs a single one for every client that attaches to it.
"""

from __future__ import annotations

import os
import sys
from dataclasses import dataclass, replace as _dc_replace

from eda_sdk.alerting.store import AlertStorePort, InMemoryAlertStore, SqliteAlertStore
from eda_sdk.config.defaults import DEFAULT_EQUIPMENT_NAME, DEFAULT_PARAMETERS
from eda_sdk.service import EdaService
from eda_sdk.store.persistence import InMemorySdkPersistence
from mcp_server.adapter import EdaMcpAdapter, resolve_display_timezone
from mcp_server.config import AuthConfig, DEFAULT_CONFIG, McpServerConfig, OPERATOR_CONFIG
from mcp_server.jsonrpc import DEMO_PLAN_NAME
from simulator import Phase1Simulator
from simulator.services.grpc_runtime import Phase1GrpcServer

try:
    from eda_sdk.governance.governed_service import GovernancePolicy, GovernedEdaService
    _GOVERNANCE_AVAILABLE = True
except ImportError:  # pragma: no cover - governance is always available in-repo
    _GOVERNANCE_AVAILABLE = False


# One hour of the demo plan: 4 parameters x 1 sample/second x 3600 seconds.
_DEFAULT_HISTORY_MAX_RECORDS = 14_400


def logger_warn(message: str) -> None:
    print(f"[mcp] {message}", file=sys.stderr, flush=True)


def _env_flag(name: str) -> bool:
    return os.environ.get(name, "").lower() in ("1", "true", "yes")


def _resolve_external_endpoint() -> str | None:
    """Resolve the gRPC endpoint of an already-running simulator, if any.

    Two ways to point the MCP server at an external simulator (e.g. one started
    by ``simulator_demo.py``) instead of bootstrapping its own in-process one:

      * ``EDA_MCP_SIMULATOR_ENDPOINT=127.0.0.1:50051`` — explicit endpoint.
      * ``EDA_MCP_DEMO_CONFIG=config/local_dev.yaml`` — read simulator
        host/grpc_port from the same demo config the simulator was started with.

    Returns None when neither is set, meaning "bootstrap an in-process simulator".
    """
    endpoint = os.environ.get("EDA_MCP_SIMULATOR_ENDPOINT", "").strip()
    if endpoint:
        return endpoint

    config_path = os.environ.get("EDA_MCP_DEMO_CONFIG", "").strip()
    if not config_path:
        return None

    from pathlib import Path

    from tools.demo_config import load_demo_config

    if not Path(config_path).exists():
        # load_demo_config silently falls back to built-in defaults, which would
        # hide a wrong path behind a coincidentally-correct endpoint.
        logger_warn(
            f"EDA_MCP_DEMO_CONFIG={config_path!r} does not exist (cwd={Path.cwd()}); "
            "falling back to built-in demo defaults"
        )

    cfg = load_demo_config(config_path)
    simulator_cfg = cfg.get("simulator", {})
    if not isinstance(simulator_cfg, dict):
        simulator_cfg = {}
    host = str(simulator_cfg.get("host", "127.0.0.1"))
    port = int(simulator_cfg.get("grpc_port", 50051))
    return f"{host}:{port}"


def _env_list(name: str) -> list[str] | None:
    """Parse a comma-separated env var into a list; None when unset."""
    raw = os.environ.get(name)
    if raw is None:
        return None
    return [item.strip() for item in raw.split(",") if item.strip()]


async def _start_demo_collection(sdk: EdaService, equipment_name: str, sampling_interval: float) -> str:
    """Define and activate a collection plan that is worth demonstrating.

    ``EdaService.start_default_collection`` subscribes only the *first* parameter
    the server reports (``ControlStateCurrState``), which carries no numeric
    signal. For an interactive demo we want the headline sensors plus every
    declared event and exception, so a natural-language question like "were
    there any alarms?" has something to find.

    Overridable via ``EDA_MCP_PLAN_PARAMETERS`` / ``EDA_MCP_PLAN_EVENTS`` /
    ``EDA_MCP_PLAN_EXCEPTIONS`` (comma-separated; empty string = subscribe none).
    """
    parameters = _env_list("EDA_MCP_PLAN_PARAMETERS")
    if parameters is None:
        parameters = list(DEFAULT_PARAMETERS)

    events = _env_list("EDA_MCP_PLAN_EVENTS")
    if events is None:
        events = [e.event_id for e in await sdk.get_events_metadata(equipment_name) if e.event_id]

    exceptions = _env_list("EDA_MCP_PLAN_EXCEPTIONS")
    if exceptions is None:
        exceptions = [
            x.exception_id for x in await sdk.get_exceptions_metadata(equipment_name) if x.exception_id
        ]

    plan_id = await sdk.define_plan(
        equipment_name=equipment_name,
        plan_name=DEMO_PLAN_NAME,
        parameters=parameters,
        sampling_interval_seconds=sampling_interval,
        events=events,
        exceptions=exceptions,
    )
    await sdk.activate_plan(equipment_name, plan_id)
    print(
        f"[mcp] activated plan '{DEMO_PLAN_NAME}' ({plan_id}): "
        f"{len(parameters)} parameters, {len(events)} events, {len(exceptions)} exceptions",
        file=sys.stderr,
        flush=True,
    )
    return plan_id


@dataclass
class McpRuntime:
    """A connected MCP backend plus everything needed to tear it down."""

    adapter: EdaMcpAdapter
    sdk: EdaService
    config: McpServerConfig
    endpoint: str
    equipment_name: str
    plan_id: str
    simulator: Phase1Simulator | None = None
    grpc_server: Phase1GrpcServer | None = None

    @property
    def owns_simulator(self) -> bool:
        return self.simulator is not None and self.grpc_server is not None

    async def shutdown(self, *, release_plan: bool = True) -> None:
        """Stop the runtime.

        When this process started the simulator it is shut down with us. When
        we attached to an external one it keeps running, so we release our own
        plan and session instead of leaving them orphaned.
        """
        try:
            await self.sdk.close_alert_store()
        except Exception:
            logger_warn("failed to close the alert store on shutdown")
        if self.owns_simulator:
            assert self.grpc_server is not None and self.simulator is not None
            self.grpc_server.run_coroutine(self.simulator.shutdown())
            self.grpc_server.stop()
            return
        if release_plan:
            try:
                await self.sdk.deactivate_plan(self.equipment_name, self.plan_id)
                await self.sdk.delete_plan(self.equipment_name, self.plan_id)
            except Exception:
                logger_warn(f"failed to clean up plan {self.plan_id} on shutdown")
        self.sdk.close()


def _demo_config_display_timezone() -> str:
    """Read ``display_timezone`` from the demo config, when one is configured.

    Keeping it in the same file that already points at the simulator means the
    setting survives a restart — an env var only set by hand gets forgotten,
    and the symptom (an agent quoting UTC) looks like the feature is broken.
    """
    config_path = os.environ.get("EDA_MCP_DEMO_CONFIG", "").strip()
    if not config_path:
        return ""
    try:
        from tools.demo_config import load_demo_config

        value = load_demo_config(config_path).get("display_timezone")
    except Exception as exc:
        logger_warn(f"could not read display_timezone from demo config: {exc}")
        return ""
    return str(value).strip() if value else ""


def _history_max_records() -> int:
    """Cap on retained records per class, i.e. how far back a query can see.

    The store is a bounded deque, so a service left running for days holds this
    many records and no more — the oldest fall off as new ones arrive. Sizing it
    is really choosing a retention window: at the demo plan's 4 parameters and a
    1s sampling interval, 14400 data records is the last hour.

    Override with ``EDA_MCP_HISTORY_MAX_RECORDS``.
    """
    raw = os.environ.get("EDA_MCP_HISTORY_MAX_RECORDS", "").strip()
    if not raw:
        return _DEFAULT_HISTORY_MAX_RECORDS
    try:
        value = int(raw)
    except ValueError:
        logger_warn(f"ignoring non-numeric EDA_MCP_HISTORY_MAX_RECORDS={raw!r}")
        return _DEFAULT_HISTORY_MAX_RECORDS
    if value <= 0:
        logger_warn(f"ignoring non-positive EDA_MCP_HISTORY_MAX_RECORDS={raw!r}")
        return _DEFAULT_HISTORY_MAX_RECORDS
    return value


_DEFAULT_ALERT_DB = "data/mcp_alerts.sqlite"


def _alert_store() -> AlertStorePort:
    """Where alert policies, triggers and decisions live.

    Policies are configuration people typed in through an MCP client, so unlike
    the bounded history deque they must survive a restart of the service. The
    default is a small SQLite file under the repository; set
    ``EDA_MCP_ALERT_DB`` to another path, or to an empty string (or ``:memory:``)
    for a throwaway in-memory store.
    """
    raw = os.environ.get("EDA_MCP_ALERT_DB")
    if raw is None:
        path = _DEFAULT_ALERT_DB
    else:
        path = raw.strip()
    if not path:
        return InMemoryAlertStore()
    if path != ":memory:":
        from pathlib import Path

        target = Path(path)
        if not target.is_absolute():
            target = Path.cwd() / target
        target.parent.mkdir(parents=True, exist_ok=True)
        path = str(target)
    return SqliteAlertStore(path)


def build_config() -> McpServerConfig:
    """Resolve the MCP server config from the environment."""
    operator_profile = _env_flag("EDA_MCP_OPERATOR_PROFILE")
    base_config = OPERATOR_CONFIG if operator_profile else DEFAULT_CONFIG
    config = _dc_replace(
        base_config,
        enabled_tool_groups=list(base_config.enabled_tool_groups) + ["notifications"],
    )
    # The operator profile gates DCP writes behind an approval token, which a
    # stdio client has no channel to obtain. Set EDA_MCP_REQUIRE_APPROVAL=0 to
    # let a demo actually create/activate plans; leave it on to show the gate.
    approval_env = os.environ.get("EDA_MCP_REQUIRE_APPROVAL")
    if approval_env is not None:
        config = _dc_replace(
            config,
            require_approval_for_dcp_write=approval_env.lower() in ("1", "true", "yes"),
        )

    # Timestamps are stored and transported as UTC; this only changes which
    # offset tool results are rendered with, so an agent reports the operator's
    # wall-clock time instead of UTC. Taken from the demo config so it survives
    # a restart, with the environment variable as an explicit override.
    # Validated here so a typo fails at startup instead of silently doing nothing.
    display_tz = os.environ.get("EDA_MCP_DISPLAY_TIMEZONE", "").strip() or _demo_config_display_timezone()
    if display_tz:
        resolve_display_timezone(display_tz)
        config = _dc_replace(
            config,
            query_defaults=_dc_replace(config.query_defaults, display_timezone=display_tz),
        )

    # A shared token is what makes a non-loopback bind acceptable under the
    # local_dev profile (see McpServerConfig.validate_startup). Without it the
    # service stays open to anyone who can reach the port, which on an office
    # network is everyone. Clients send it as "Authorization: Bearer <token>".
    bearer_token = os.environ.get("EDA_MCP_BEARER_TOKEN", "").strip()
    if bearer_token:
        config = _dc_replace(
            config,
            auth=AuthConfig(required=True, mode="static_bearer", bearer_token=bearer_token),
        )
    return config


async def bootstrap_runtime(config: McpServerConfig | None = None) -> McpRuntime:
    """Connect to (or start) a simulator and return a ready MCP adapter."""
    config = config or build_config()

    equipment_name = os.environ.get("EDA_MCP_EQUIPMENT_NAME", "").strip() or DEFAULT_EQUIPMENT_NAME
    sampling_interval = float(os.environ.get("EDA_MCP_SAMPLING_INTERVAL", "1.0"))
    external_endpoint = _resolve_external_endpoint()

    simulator: Phase1Simulator | None = None
    grpc_server: Phase1GrpcServer | None = None

    if external_endpoint:
        # Attach mode: the simulator lives in another process (simulator_demo.py).
        endpoint = external_endpoint
        print(f"[mcp] attaching to external simulator at {endpoint}", file=sys.stderr, flush=True)
    else:
        # Self-contained mode: bootstrap a private in-process simulator.
        simulator = Phase1Simulator()
        grpc_server = Phase1GrpcServer(simulator)
        grpc_server.start()
        endpoint = grpc_server.endpoint
        print(f"[mcp] started in-process simulator at {endpoint}", file=sys.stderr, flush=True)

    # Every client attached to a shared simulator should have its own identity:
    # under strict_standard a second session for the same principal supersedes
    # the first (and deactivates its DCPs), so several MCP servers sharing one
    # account end up evicting each other. The account must exist in the
    # simulator's ACL, hence the default stays the seeded one.
    principal_id = os.environ.get("EDA_MCP_PRINCIPAL_ID", "").strip() or None
    password = os.environ.get("EDA_MCP_PASSWORD", "").strip() or None

    alert_store = _alert_store()
    sdk = EdaService(
        e132_endpoint=endpoint,
        e134_endpoint=endpoint,
        store=InMemorySdkPersistence(max_records_per_class=_history_max_records()),
        alert_store=alert_store,
    )
    print(
        f"[mcp] alert policies stored in "
        f"{getattr(alert_store, '_db_path', None) or 'memory'}",
        file=sys.stderr,
        flush=True,
    )
    print(
        f"[mcp] connecting to {equipment_name} as "
        f"{principal_id or 'the SDK default principal'} (pid {os.getpid()})",
        file=sys.stderr,
        flush=True,
    )
    await sdk.connect(equipment_name, principal_id=principal_id, password=password)
    plan_id = await _start_demo_collection(sdk, equipment_name, sampling_interval)

    if _GOVERNANCE_AVAILABLE:
        policy = GovernancePolicy(
            max_time_range_hours=config.query_defaults.max_time_range_hours,
            max_query_limit=config.query_defaults.max_limit,
            default_query_limit=config.query_defaults.default_limit,
            max_parameters_per_query=config.query_defaults.max_parameters_per_call,
            require_approval_for_dcp_write=config.require_approval_for_dcp_write,
        )
        adapter = EdaMcpAdapter(GovernedEdaService(sdk, policy=policy), config=config)
    else:
        adapter = EdaMcpAdapter(sdk, config=config)

    # Close the Phase 4 notify-then-query gap: feed every stored record into
    # the adapter's NotificationManager so eda_get_notifications actually
    # reports live arrivals instead of staying empty.
    async def _publish(record: object) -> None:
        record_class = type(record).__name__.removesuffix("Record").lower()
        await adapter._maybe_publish_notification(
            getattr(record, "equipment_name", None), record_class, [record]
        )

    sdk._consumer.add_observer(_publish)

    return McpRuntime(
        adapter=adapter,
        sdk=sdk,
        config=config,
        endpoint=endpoint,
        equipment_name=equipment_name,
        plan_id=plan_id,
        simulator=simulator,
        grpc_server=grpc_server,
    )
