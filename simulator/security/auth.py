from __future__ import annotations

import dataclasses
import hmac
import os
from dataclasses import dataclass, field
from datetime import UTC, datetime

from eda_sdk.security.hashing import (
    LEGACY_E132_SHA256_HASH_ALGORITHM,
    STANDARD_HASH_ALGORITHM,
    derive_acl_password_hash,
)


class AuthorizationError(PermissionError):
    pass


class AuthenticationError(PermissionError):
    pass


class LastAdminProtectionError(PermissionError):
    pass


@dataclass(frozen=True)
class CredentialPolicy:
    lockout_threshold: int = 5
    current_hash_version: str = STANDARD_HASH_ALGORITHM
    minimum_password_length: int = 8
    admin_privilege: str = "security.admin"
    break_glass_last_admin: bool = False


@dataclass
class PrincipalRecord:
    principal_id: str
    password: str
    privileges: frozenset[str]
    salt: bytes = b""
    failed_attempts: int = 0
    locked_out: bool = False
    password_hash_version: str = "plain-v0"
    password_rotated_at: str | None = None
    password_rotation_count: int = 0
    roles: frozenset[str] = field(default_factory=frozenset)


class AuthService:
    def __init__(self, principals: list[PrincipalRecord], policy: CredentialPolicy | None = None) -> None:
        self._principals = {principal.principal_id: principal for principal in principals}
        self._policy = policy or CredentialPolicy()
        self._metrics = {
            "auth_successes_total": 0,
            "auth_failures_total": 0,
            "auth_lockouts_total": 0,
            "password_rotations_total": 0,
            "hash_migrations_total": 0,
            "last_admin_protection_denials_total": 0,
        }

    def authenticate(self, principal_id: str, password: str) -> PrincipalRecord:
        principal = self._principals.get(principal_id)
        if principal is None:
            self._metrics["auth_failures_total"] += 1
            raise AuthenticationError("invalid principal credentials")
        if principal.locked_out:
            self._metrics["auth_failures_total"] += 1
            raise AuthenticationError("principal account is locked out")
        if not self._password_matches(principal, password):
            principal.failed_attempts += 1
            self._metrics["auth_failures_total"] += 1
            if principal.failed_attempts >= self._policy.lockout_threshold:
                principal.locked_out = True
                self._metrics["auth_lockouts_total"] += 1
            raise AuthenticationError("invalid principal credentials")
        # Successful auth — reset counter
        principal.failed_attempts = 0
        self._metrics["auth_successes_total"] += 1
        return principal

    def _password_matches(self, principal: PrincipalRecord, password: str) -> bool:
        if principal.password_hash_version in {
            STANDARD_HASH_ALGORITHM,
            LEGACY_E132_SHA256_HASH_ALGORITHM,
        }:
            try:
                digest = derive_acl_password_hash(
                    password,
                    principal.salt,
                    hash_algorithm=principal.password_hash_version,
                ).hex()
            except ValueError:
                return False
            return hmac.compare_digest(principal.password, digest)
        return principal.password == password

    def get_principal(self, principal_id: str) -> PrincipalRecord:
        principal = self._principals.get(principal_id)
        if principal is None:
            raise AuthenticationError("unknown principal")
        return principal

    def principals(self) -> list[PrincipalRecord]:
        return list(self._principals.values())

    @property
    def policy(self) -> CredentialPolicy:
        return self._policy

    def add_principal(self, record: PrincipalRecord) -> None:
        self._principals[record.principal_id] = record

    def remove_principal(self, principal_id: str, *, break_glass: bool = False) -> None:
        self._ensure_not_last_admin(principal_id, frozenset(), removing=True, break_glass=break_glass)
        self._principals.pop(principal_id, None)

    def update_privileges(
        self,
        principal_id: str,
        privileges: frozenset[str],
        *,
        break_glass: bool = False,
    ) -> None:
        principal = self._principals.get(principal_id)
        if principal is None:
            raise AuthenticationError("unknown principal")
        self._ensure_not_last_admin(principal_id, privileges, removing=False, break_glass=break_glass)
        self._principals[principal_id] = dataclasses.replace(principal, privileges=privileges)

    def add_role_to_principal(self, principal_id: str, role_id: str) -> None:
        principal = self._principals.get(principal_id)
        if principal is None:
            raise AuthenticationError("unknown principal")
        self._principals[principal_id] = dataclasses.replace(
            principal, roles=frozenset(principal.roles | {role_id})
        )

    def remove_role_from_principal(self, principal_id: str, role_id: str) -> None:
        principal = self._principals.get(principal_id)
        if principal is None:
            raise AuthenticationError("unknown principal")
        self._principals[principal_id] = dataclasses.replace(
            principal, roles=frozenset(principal.roles - {role_id})
        )

    def record_auth_success(self) -> None:
        self._metrics["auth_successes_total"] += 1

    def record_auth_failure(self, *, locked_out: bool = False) -> None:
        self._metrics["auth_failures_total"] += 1
        if locked_out:
            self._metrics["auth_lockouts_total"] += 1

    def set_locked_out(self, principal_id: str, locked: bool) -> None:
        principal = self._principals.get(principal_id)
        if principal is None:
            raise AuthenticationError("unknown principal")
        principal.locked_out = locked
        if not locked:
            principal.failed_attempts = 0

    def change_password(self, principal_id: str, old_password: str, new_password: str) -> PrincipalRecord:
        principal = self.authenticate(principal_id, old_password)
        if len(new_password) < self._policy.minimum_password_length:
            raise AuthenticationError("password does not meet credential policy")
        return self.set_password(principal_id, new_password)

    def set_password(self, principal_id: str, new_password: str) -> PrincipalRecord:
        principal = self.get_principal(principal_id)
        hash_version = self._policy.current_hash_version
        if hash_version in {STANDARD_HASH_ALGORITHM, LEGACY_E132_SHA256_HASH_ALGORITHM}:
            principal.salt = os.urandom(16)
            principal.password = derive_acl_password_hash(
                new_password,
                principal.salt,
                hash_algorithm=hash_version,
            ).hex()
        else:
            principal.password = new_password
        principal.password_hash_version = hash_version
        principal.password_rotated_at = datetime.now(UTC).isoformat()
        principal.password_rotation_count += 1
        self._metrics["password_rotations_total"] += 1
        return principal

    def set_e132_password_hash(self, principal_id: str, salt: bytes, password_hash: bytes) -> PrincipalRecord:
        principal = self.get_principal(principal_id)
        principal.salt = salt
        principal.password = password_hash.hex()
        principal.password_hash_version = STANDARD_HASH_ALGORITHM
        principal.password_rotated_at = datetime.now(UTC).isoformat()
        principal.password_rotation_count += 1
        self._metrics["password_rotations_total"] += 1
        return principal

    def migrate_hash_version(self, principal_id: str, target_version: str | None = None) -> PrincipalRecord:
        principal = self.get_principal(principal_id)
        principal.password_hash_version = target_version or self._policy.current_hash_version
        self._metrics["hash_migrations_total"] += 1
        return principal

    def metrics(self) -> dict[str, int]:
        locked_accounts = sum(1 for principal in self._principals.values() if principal.locked_out)
        return {
            **self._metrics,
            "locked_accounts": locked_accounts,
            "principal_count": len(self._principals),
            "lockout_threshold": self._policy.lockout_threshold,
        }

    def diagnostics(self) -> dict[str, object]:
        return {
            "credential_policy": {
                "lockout_threshold": self._policy.lockout_threshold,
                "current_hash_version": self._policy.current_hash_version,
                "minimum_password_length": self._policy.minimum_password_length,
                "admin_privilege": self._policy.admin_privilege,
                "break_glass_last_admin": self._policy.break_glass_last_admin,
            },
            "principals": [
                {
                    "principal_id": principal.principal_id,
                    "privileges": sorted(principal.privileges),
                    "failed_attempts": principal.failed_attempts,
                    "locked_out": principal.locked_out,
                    "password_hash_version": principal.password_hash_version,
                    "password_rotated_at": principal.password_rotated_at,
                    "password_rotation_count": principal.password_rotation_count,
                    "secret_material_redacted": True,
                }
                for principal in sorted(self._principals.values(), key=lambda item: item.principal_id)
            ],
        }

    def _ensure_not_last_admin(
        self,
        principal_id: str,
        replacement_privileges: frozenset[str],
        *,
        removing: bool,
        break_glass: bool,
    ) -> None:
        if break_glass or self._policy.break_glass_last_admin:
            return
        principal = self._principals.get(principal_id)
        if principal is None or self._policy.admin_privilege not in principal.privileges:
            return

        active_admins = 0
        for candidate_id, candidate in self._principals.items():
            if candidate.locked_out:
                continue
            if candidate_id == principal_id:
                if removing:
                    continue
                if self._policy.admin_privilege not in replacement_privileges:
                    continue
            elif self._policy.admin_privilege not in candidate.privileges:
                continue
            active_admins += 1

        if active_admins == 0:
            self._metrics["last_admin_protection_denials_total"] += 1
            raise LastAdminProtectionError("cannot remove the last active security admin")

    @staticmethod
    def require(principal: PrincipalRecord, privilege: str) -> None:
        if privilege not in principal.privileges:
            raise AuthorizationError(f"principal lacks privilege: {privilege}")
