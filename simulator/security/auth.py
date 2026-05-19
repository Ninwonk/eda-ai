from __future__ import annotations

from dataclasses import dataclass, field


class AuthorizationError(PermissionError):
    pass


class AuthenticationError(PermissionError):
    pass


@dataclass
class PrincipalRecord:
    principal_id: str
    password: str
    privileges: frozenset[str]
    failed_attempts: int = 0
    locked_out: bool = False


class AuthService:
    def __init__(self, principals: list[PrincipalRecord]) -> None:
        self._principals = {principal.principal_id: principal for principal in principals}

    def authenticate(self, principal_id: str, password: str) -> PrincipalRecord:
        principal = self._principals.get(principal_id)
        if principal is None:
            raise AuthenticationError("invalid principal credentials")
        if principal.locked_out:
            raise AuthenticationError("principal account is locked out")
        if principal.password != password:
            principal.failed_attempts += 1
            raise AuthenticationError("invalid principal credentials")
        # Successful auth — reset counter
        principal.failed_attempts = 0
        return principal

    def get_principal(self, principal_id: str) -> PrincipalRecord:
        principal = self._principals.get(principal_id)
        if principal is None:
            raise AuthenticationError("unknown principal")
        return principal

    def principals(self) -> list[PrincipalRecord]:
        return list(self._principals.values())

    def add_principal(self, record: PrincipalRecord) -> None:
        self._principals[record.principal_id] = record

    def remove_principal(self, principal_id: str) -> None:
        self._principals.pop(principal_id, None)

    def update_privileges(self, principal_id: str, privileges: frozenset[str]) -> None:
        principal = self._principals.get(principal_id)
        if principal is None:
            raise AuthenticationError("unknown principal")
        self._principals[principal_id] = PrincipalRecord(
            principal_id=principal.principal_id,
            password=principal.password,
            privileges=privileges,
            failed_attempts=principal.failed_attempts,
            locked_out=principal.locked_out,
        )

    def set_locked_out(self, principal_id: str, locked: bool) -> None:
        principal = self._principals.get(principal_id)
        if principal is None:
            raise AuthenticationError("unknown principal")
        principal.locked_out = locked

    @staticmethod
    def require(principal: PrincipalRecord, privilege: str) -> None:
        if privilege not in principal.privileges:
            raise AuthorizationError(f"principal lacks privilege: {privilege}")
