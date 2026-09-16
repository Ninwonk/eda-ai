from __future__ import annotations

import ipaddress
from dataclasses import dataclass, field


COMPATIBILITY_PROFILES = frozenset(
    {
        "strict_standard",
        "simulator_extended",
        "vendor_compat",
        "local_dev",
    }
)


@dataclass(frozen=True)
class ProfileValidationResult:
    profile: str
    valid: bool
    errors: tuple[str, ...] = ()
    warnings: tuple[str, ...] = ()


@dataclass(frozen=True)
class SecurityProfileConfig:
    profile: str = "local_dev"
    bind_host: str = "127.0.0.1"
    insecure_grpc: bool = True
    tls_enabled: bool = False
    mtls_enabled: bool = False
    server_certificate_path: str | None = None
    server_private_key_path: str | None = None
    client_ca_path: str | None = None
    certificate_identity_policy: dict[str, str] = field(default_factory=dict)
    allow_nonlocal_local_dev: bool = False
    # Whether one principal may hold several E132 sessions at once. When False
    # a new session supersedes the principal's existing one (and deactivates the
    # DCPs it owned). ``None`` resolves per profile: strict_standard keeps the
    # one-session-per-principal rule, the looser profiles allow concurrency so
    # that several local demo clients can share the seeded account.
    allow_concurrent_sessions_per_principal: bool | None = None
    generated_proto_freeze_set: str = "SEMI E125/E132/E134 02-1225 generated protos"

    @property
    def concurrent_sessions_per_principal(self) -> bool:
        """Resolved value of ``allow_concurrent_sessions_per_principal``."""
        if self.allow_concurrent_sessions_per_principal is not None:
            return self.allow_concurrent_sessions_per_principal
        return self.profile != "strict_standard"

    def validate(self) -> ProfileValidationResult:
        errors: list[str] = []
        warnings: list[str] = []

        if self.profile not in COMPATIBILITY_PROFILES:
            errors.append(f"unknown compatibility profile: {self.profile}")

        if self.profile == "local_dev":
            if self.insecure_grpc and not self.allow_nonlocal_local_dev and not _is_local_address(self.bind_host):
                errors.append("local_dev insecure gRPC may bind only to localhost addresses")
            if self.mtls_enabled:
                warnings.append("local_dev mTLS is allowed but not required")
        else:
            if self.insecure_grpc:
                errors.append(f"{self.profile} profile must not use insecure gRPC")
            if not self.tls_enabled:
                errors.append(f"{self.profile} profile requires TLS to be enabled")
            if not self.server_certificate_path:
                errors.append(f"{self.profile} profile requires server_certificate_path")
            if not self.server_private_key_path:
                errors.append(f"{self.profile} profile requires server_private_key_path")
            if self.mtls_enabled:
                if not self.client_ca_path:
                    errors.append(f"{self.profile} mTLS requires client_ca_path")
                if not self.certificate_identity_policy:
                    errors.append(f"{self.profile} mTLS requires certificate_identity_policy")

        return ProfileValidationResult(
            profile=self.profile,
            valid=not errors,
            errors=tuple(errors),
            warnings=tuple(warnings),
        )

    def diagnostics(self) -> dict[str, object]:
        validation = self.validate()
        return {
            "profile": self.profile,
            "valid": validation.valid,
            "errors": list(validation.errors),
            "warnings": list(validation.warnings),
            "transport": {
                "insecure_grpc": self.insecure_grpc,
                "tls_enabled": self.tls_enabled,
                "mtls_enabled": self.mtls_enabled,
                "server_certificate_configured": self.server_certificate_path is not None,
                "server_private_key_configured": self.server_private_key_path is not None,
                "client_ca_configured": self.client_ca_path is not None,
                "certificate_identity_policy_configured": bool(self.certificate_identity_policy),
            },
            "sessions": {
                "concurrent_sessions_per_principal": self.concurrent_sessions_per_principal,
                "explicitly_configured": self.allow_concurrent_sessions_per_principal is not None,
            },
            "local_dev_guardrail": {
                "bind_host": self.bind_host,
                "localhost_only": self.profile == "local_dev" and self.insecure_grpc,
                "override_enabled": self.allow_nonlocal_local_dev,
            },
        }


def _is_local_address(host: str) -> bool:
    normalized = host.strip().lower()
    if normalized in {"localhost", "127.0.0.1", "::1"}:
        return True
    try:
        ip = ipaddress.ip_address(normalized)
    except ValueError:
        return False
    return ip.is_loopback
