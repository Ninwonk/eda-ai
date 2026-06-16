from __future__ import annotations

import hashlib
import hmac


PBKDF2_ITERATIONS = 100_000
STANDARD_HASH_ALGORITHM = "pbkdf2-hmac-sha256-100000"
LEGACY_E132_SHA256_HASH_ALGORITHM = "e132-sha256-v1"

SESSION_ID_METADATA_KEY = "sessionidhash"
CLIENT_ID_METADATA_KEY = "clientidhash"
LEGACY_SESSION_ID_METADATA_KEY = "session-id"


def normalize_hash_algorithm(hash_algorithm: str | None) -> str:
    return (hash_algorithm or STANDARD_HASH_ALGORITHM).strip().lower()


def derive_acl_password_hash(
    password: str,
    salt: bytes,
    *,
    hash_algorithm: str | None = None,
) -> bytes:
    algorithm = normalize_hash_algorithm(hash_algorithm)
    if algorithm == STANDARD_HASH_ALGORITHM:
        return hashlib.pbkdf2_hmac(
            "sha256",
            password.encode("utf-8"),
            salt,
            PBKDF2_ITERATIONS,
        )
    if algorithm == LEGACY_E132_SHA256_HASH_ALGORITHM:
        return hashlib.sha256(salt + password.encode("utf-8")).digest()
    raise ValueError(f"unsupported E132 hash algorithm: {hash_algorithm!r}")


def compute_challenge_password_hash(
    password_hash: bytes,
    challenge_token: bytes,
    *,
    hash_algorithm: str | None = None,
) -> bytes:
    algorithm = normalize_hash_algorithm(hash_algorithm)
    if algorithm == STANDARD_HASH_ALGORITHM:
        return hmac.new(password_hash, challenge_token, hashlib.sha256).digest()
    if algorithm == LEGACY_E132_SHA256_HASH_ALGORITHM:
        return hashlib.sha256(challenge_token + password_hash).digest()
    raise ValueError(f"unsupported E132 hash algorithm: {hash_algorithm!r}")


def hash_identifier(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def build_session_metadata(
    session_id: str | None,
    client_id: str | None,
    *,
    include_legacy_session_id: bool = False,
) -> tuple[tuple[str, str], ...]:
    metadata: list[tuple[str, str]] = []
    if session_id:
        metadata.append((SESSION_ID_METADATA_KEY, hash_identifier(session_id)))
        if include_legacy_session_id:
            metadata.append((LEGACY_SESSION_ID_METADATA_KEY, session_id))
    if client_id:
        metadata.append((CLIENT_ID_METADATA_KEY, hash_identifier(client_id)))
    return tuple(metadata)
