from __future__ import annotations

from dataclasses import dataclass


class AuthorizationError(PermissionError):
    pass


class AuthenticationError(PermissionError):
    pass


@dataclass(frozen=True)
class PrincipalRecord:
    principal_id: str
    password: str
    privileges: frozenset[str]


class AuthService:
    def __init__(self, principals: list[PrincipalRecord]) -> None:
        self._principals = {principal.principal_id: principal for principal in principals}

    def authenticate(self, principal_id: str, password: str) -> PrincipalRecord:
        principal = self._principals.get(principal_id)
        if principal is None or principal.password != password:
            raise AuthenticationError("invalid principal credentials")
        return principal

    def get_principal(self, principal_id: str) -> PrincipalRecord:
        principal = self._principals.get(principal_id)
        if principal is None:
            raise AuthenticationError("unknown principal")
        return principal

    def principals(self) -> list[PrincipalRecord]:
        return list(self._principals.values())

    @staticmethod
    def require(principal: PrincipalRecord, privilege: str) -> None:
        if privilege not in principal.privileges:
            raise AuthorizationError(f"principal lacks privilege: {privilege}")
