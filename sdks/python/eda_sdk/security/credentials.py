"""Credential provider abstraction for SDK authentication.

Callers never pass plaintext passwords through tool arguments; credentials are
resolved from a provider by reference.  The PlaintextCredentialProvider is
provided for local-dev and test use only.
"""
from __future__ import annotations

import os
from pathlib import Path
from typing import Protocol, runtime_checkable


@runtime_checkable
class CredentialProvider(Protocol):
    """Protocol for objects that resolve ACL passwords by reference."""

    def get_password(self, credential_ref: str) -> str:
        """Resolve *credential_ref* to a plaintext password.

        Implementations must **not** log the return value.
        """
        ...


class PlaintextCredentialProvider:
    """Returns the credential reference value verbatim as the password.

    This provider is for **local-dev and test use only**.  It stores no
    secrets but treats the ``credential_ref`` string itself as the password,
    which is only acceptable when the password *is* public knowledge (e.g. the
    hard-coded simulator password used in integration tests).
    """

    def get_password(self, credential_ref: str) -> str:
        return credential_ref


class EnvCredentialProvider:
    """Resolves credentials from OS environment variables.

    ``credential_ref`` is the name of the environment variable that holds the
    plaintext password.
    """

    def get_password(self, credential_ref: str) -> str:
        value = os.environ.get(credential_ref)
        if value is None:
            raise RuntimeError(
                f"Credential '{credential_ref}' not found in environment. "
                f"Set the {credential_ref!r} environment variable."
            )
        return value


class FileCredentialProvider:
    """Resolves credentials from plain-text files (one password per file).

    ``credential_ref`` is the path to a file whose contents (stripped of
    leading/trailing whitespace) are used as the password.  File permissions
    should restrict read access to the SDK process only.
    """

    def get_password(self, credential_ref: str) -> str:
        path = Path(credential_ref)
        if not path.exists():
            raise RuntimeError(
                f"Credential file '{credential_ref}' does not exist."
            )
        return path.read_text(encoding="utf-8").strip()


__all__ = [
    "CredentialProvider",
    "EnvCredentialProvider",
    "FileCredentialProvider",
    "PlaintextCredentialProvider",
]
