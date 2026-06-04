from __future__ import annotations

import platform
import socket
import subprocess
from dataclasses import dataclass
from typing import Iterable


@dataclass(frozen=True)
class PortBinding:
    label: str
    host: str
    port: int


@dataclass(frozen=True)
class PortConflict:
    binding: PortBinding
    reason: str
    owner_pid: str | None = None


def find_port_conflicts(bindings: Iterable[PortBinding]) -> list[PortConflict]:
    conflicts: list[PortConflict] = []
    seen: list[PortBinding] = []
    for binding in bindings:
        duplicate = next(
            (
                existing
                for existing in seen
                if existing.port == binding.port
                and _hosts_overlap(existing.host, binding.host)
            ),
            None,
        )
        if duplicate is not None:
            conflicts.append(
                PortConflict(
                    binding=binding,
                    reason=f"duplicates {duplicate.label}",
                )
            )
            continue
        seen.append(binding)

        if _can_bind(binding.host, binding.port):
            continue
        conflicts.append(
            PortConflict(
                binding=binding,
                reason="already in use",
                owner_pid=_owner_pid_for_listening_port(binding.host, binding.port),
            )
        )
    return conflicts


def ensure_ports_available(
    bindings: Iterable[PortBinding],
    *,
    context: str,
    config_path: str | None = None,
) -> None:
    conflicts = find_port_conflicts(bindings)
    if not conflicts:
        return

    lines = [f"Port conflict detected before starting {context}:"]
    for conflict in conflicts:
        binding = conflict.binding
        owner = f" (pid {conflict.owner_pid})" if conflict.owner_pid else ""
        lines.append(
            f"- {binding.label} {binding.host}:{binding.port} is {conflict.reason}{owner}"
        )
    if config_path:
        lines.append(f"Stop the process using the port or update {config_path}.")
    else:
        lines.append("Stop the process using the port or update the demo config.")
    raise SystemExit("\n".join(lines))


def _can_bind(host: str, port: int) -> bool:
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
            sock.bind((host, port))
        return True
    except OSError:
        return False


def _owner_pid_for_listening_port(host: str, port: int) -> str | None:
    if platform.system() != "Windows":
        return None
    try:
        result = subprocess.run(
            ["netstat", "-ano", "-p", "tcp"],
            capture_output=True,
            check=False,
            text=True,
            timeout=3,
        )
    except Exception:
        return None
    if result.returncode != 0:
        return None

    host_matches = {host, "0.0.0.0", "::", "[::]"}
    for line in result.stdout.splitlines():
        parts = line.split()
        if len(parts) < 5 or parts[0].upper() != "TCP":
            continue
        local_address = parts[1]
        state = parts[3].upper()
        pid = parts[4]
        if state != "LISTENING":
            continue
        parsed_host, parsed_port = _split_netstat_address(local_address)
        if parsed_port == port and parsed_host in host_matches:
            return pid
    return None


def _hosts_overlap(left: str, right: str) -> bool:
    wildcard_hosts = {"0.0.0.0", "::", "[::]"}
    return left == right or left in wildcard_hosts or right in wildcard_hosts


def _split_netstat_address(address: str) -> tuple[str, int | None]:
    if address.startswith("["):
        end = address.rfind("]:")
        if end == -1:
            return address, None
        host = address[1:end]
        port_text = address[end + 2 :]
    else:
        host, _, port_text = address.rpartition(":")
    try:
        return host, int(port_text)
    except ValueError:
        return host, None
