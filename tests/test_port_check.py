from __future__ import annotations

import socket

import pytest

from tools.port_check import PortBinding, ensure_ports_available, find_port_conflicts


def test_find_port_conflicts_detects_listening_socket() -> None:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        sock.listen(1)
        port = int(sock.getsockname()[1])

        conflicts = find_port_conflicts((PortBinding("test service", "127.0.0.1", port),))

    assert len(conflicts) == 1
    assert conflicts[0].binding.label == "test service"
    assert conflicts[0].reason == "already in use"


def test_ensure_ports_available_reports_duplicate_configured_ports() -> None:
    with pytest.raises(SystemExit) as exc_info:
        ensure_ports_available(
            (
                PortBinding("first", "127.0.0.1", 51080),
                PortBinding("second", "127.0.0.1", 51080),
            ),
            context="demo",
            config_path="config/local_dev.yaml",
        )

    message = str(exc_info.value)
    assert "Port conflict detected before starting demo" in message
    assert "second 127.0.0.1:51080 is duplicates first" in message
    assert "config/local_dev.yaml" in message


def test_find_port_conflicts_treats_wildcard_host_as_duplicate() -> None:
    conflicts = find_port_conflicts(
        (
            PortBinding("first", "0.0.0.0", 53080),
            PortBinding("second", "127.0.0.1", 53080),
        )
    )

    assert len(conflicts) == 1
    assert conflicts[0].reason == "duplicates first"
