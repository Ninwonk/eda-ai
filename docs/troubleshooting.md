# Troubleshooting Guide

Common failures when running the EDA alpha demo, their causes, and fixes.

---

## 1. Port already in use

**Symptom**

```
OSError: [Errno 98] Address already in use
grpc._channel._InactiveRpcError: port 50051 is already in use
```

or the gRPC server starts but the SDK immediately fails to connect.

**Cause**

A previous demo process was not cleanly shut down, or another service is
already bound to the same port (default: 50051 for gRPC, 50100 for the
Consumer receiver).

**Fix**

Find and terminate the conflicting process:

```powershell
# Windows — find the process holding port 50051
netstat -ano | findstr :50051
taskkill /PID <PID> /F
```

```bash
# Linux / macOS
lsof -ti:50051 | xargs kill -9
```

Alternatively, configure a different port in `config/demo_default.yaml`:

```yaml
simulator:
  grpc_port: 50055   # pick a free port
sdk_demo:
  grpc_port: 50055
  consumer_port: 50105
```

---

## 2. Certificate generation failure

**Symptom**

```
openssl not found on PATH.
```

or

```
Command failed (exit 1): openssl genrsa ...
```

**Cause**

`openssl` is not installed or not on the system PATH.

**Fix — Windows**

Install OpenSSL from <https://slproweb.com/products/Win32OpenSSL.html> (the
"Win64 OpenSSL" full installer).  Then add the `bin` directory to your PATH:

```powershell
$env:PATH += ";C:\Program Files\OpenSSL-Win64\bin"
```

Or use Git for Windows' bundled openssl:

```powershell
$env:PATH += ";C:\Program Files\Git\usr\bin"
```

**Fix — Linux / macOS**

```bash
# Debian / Ubuntu
sudo apt install openssl

# macOS (Homebrew)
brew install openssl
```

**Workaround**

If you cannot install openssl, skip cert generation and use the insecure
`local_dev` profile (no TLS):

```powershell
uv run python tools/bootstrap_alpha_demo.py --skip-certs
```

---

## 3. gRPC TLS handshake failure

**Symptom**

```
grpc._channel._InactiveRpcError: StatusCode.UNAVAILABLE
  details = "failed to connect to all addresses"
grpc._channel._InactiveRpcError: StatusCode.UNAVAILABLE
  details = "SSL_ERROR_SSL ... certificate verify failed"
```

**Cause A — Certificate path mismatch**

The `config/simulator_tls_demo.yaml` points to cert files that do not exist
or have been moved.  Check the paths:

```yaml
security:
  server_certificate_path: certs/generated/server.crt
  server_private_key_path: certs/generated/server.key
  client_ca_path:          certs/generated/ca.crt
```

Regenerate if needed:

```powershell
uv run python tools/generate_demo_certs.py
```

**Cause B — SDK connecting to wrong host / using wrong CA**

The `EquipmentConnection.tls_ca_cert` must point to the CA that signed the
server certificate.  For self-signed demo certs this is `certs/generated/ca.crt`.

**Cause C — Certificate SAN mismatch**

The demo CA issues a cert valid for `localhost` and `127.0.0.1`.  If the
SDK connects to `::1` (IPv6 loopback) or to the machine's hostname instead
of `127.0.0.1` the TLS handshake will fail with a hostname verification
error.

Fix: always use `host="127.0.0.1"` when connecting the SDK to the demo
simulator.

**Cause D — Expired certs**

Demo certs are valid for 365 days.  Regenerate if expired:

```powershell
uv run python tools/generate_demo_certs.py
```

---

## 4. No records received

**Symptom**

```
EdaTimeoutError: timed out waiting for 10 records after 10.0 s
```

or `wait_for_records()` / `sdk.query_collected_data()` returns an empty list.

**Cause A — DCP not activated**

`sdk.connect()` alone does not start data collection.  You must also call
`start_default_collection()` (or `define_plan()` + `activate_plan()`):

```python
await sdk.connect()
plan = await sdk.start_default_collection(sampling_interval_seconds=0.5)
await sdk.wait_for_records(min_records=10, timeout_seconds=15.0)
```

**Cause B — Scenario engine not started**

When running `simulator_demo.py` with `--scenario`, the tick task must be
wired through the gRPC server's event loop.  The demo does this
automatically; if you construct the simulator manually make sure to call:

```python
grpc_server.run_coroutine(simulator._ensure_scenario_tick_task())
```

**Cause C — Consumer receiver not reachable**

The Consumer gRPC server (receiver) listens on a separate port (default
50100).  The simulator pushes DCRs to the endpoint registered during
`EstablishSession`.  If a firewall blocks that port, or if the Consumer
server failed to start, no records will arrive.

Check that the Consumer server started:

```python
status = await sdk.get_consumer_status(equipment_name)
print(status.server_running, status.endpoint)
```

**Cause D — Sampling interval too long**

If `sampling_interval_seconds` is large (e.g. 5.0) and the timeout is short
you may not accumulate enough records.  Use a small interval for demos:

```python
await sdk.start_default_collection(sampling_interval_seconds=0.1)
```

---

## 5. Proto import error

**Symptom**

```
ModuleNotFoundError: No module named 'semi_e134_02_1225_pb2'
ImportError: cannot import name 'semi_e179_pb2' from 'semi_e179_02_1225_pb2'
```

**Cause**

The generated gRPC/protobuf Python stubs in `protos/generated/` are missing
or out of date.  They are excluded from version control and must be
generated locally.

**Fix**

```powershell
uv run python tools/generate_proto.py
```

This runs `grpc_tools.protoc` against every `*.proto` file in `protos/` and
writes the generated stubs to `protos/generated/`.

If `grpc_tools` is not found, make sure the dev dependencies are installed:

```powershell
uv sync --dev
```

---

## 6. Session authentication failure

**Symptom**

```
eda_sdk.errors.EdaAuthenticationError: authentication failed for principal 'ADMIN'
eda_sdk.errors.EdaAccountLockedError: account locked after N failed attempts
```

**Cause A — Wrong credentials**

The default demo credentials are:

| Field        | Value          |
|---|---|
| Principal ID | `ADMIN`        |
| Password     | `admin`        |

These are configured in `simulator/config/defaults.py` and
`sdks/python/eda_sdk/config/defaults.py`.

**Cause B — Account locked out**

After 5 consecutive failed authentication attempts the simulator locks the
account.  Restart the simulator process to reset the lockout state (the
in-memory simulator does not persist lockout across restarts).

---

## 7. Smoke report shows `approval_required_triggered: false`

**Symptom**

The alpha smoke report has `governance.approval_required_triggered = false`
and the overall status is `fail`.

**Cause**

The governance probe in `alpha_smoke.py` calls `define_plan()` via
`GovernedEdaService` with `require_approval_for_dcp_write=True`.  If the
`GovernedEdaService` is not wrapping the SDK (e.g. you are using `EdaService`
directly in the smoke) the approval gate is bypassed.

**Fix**

Ensure the smoke harness constructs `GovernedEdaService` with the policy:

```python
from eda_sdk.governance import GovernedEdaService, GovernancePolicy
governed = GovernedEdaService(
    sdk,
    policy=GovernancePolicy(require_approval_for_dcp_write=True)
)
```

---

## Getting more detail

Enable DEBUG logging to see every gRPC call and error:

```python
import logging
logging.basicConfig(level=logging.DEBUG)
```

Or run the bootstrap with verbose output piped to a file:

```powershell
uv run python tools/bootstrap_alpha_demo.py --report-json report.json 2>&1 | Tee-Object bootstrap.log
```
