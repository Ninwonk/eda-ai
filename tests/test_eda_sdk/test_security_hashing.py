from __future__ import annotations

from eda_sdk.security.hashing import (
    CLIENT_ID_METADATA_KEY,
    SESSION_ID_METADATA_KEY,
    build_session_metadata,
    compute_challenge_password_hash,
    derive_acl_password_hash,
    hash_identifier,
)


def test_standard_e132_hashing_matches_fixed_vector() -> None:
    password_hash = derive_acl_password_hash(
        "phase1-secret",
        bytes.fromhex("00112233445566778899aabbccddeeff"),
    )
    challenge_hash = compute_challenge_password_hash(
        password_hash,
        bytes.fromhex("102030405060708090a0b0c0d0e0f000"),
    )

    assert password_hash.hex() == (
        "345d9d223298c3feb8e7bd5053a455308587772945ce34bdfab5c9c505acff0d"
    )
    assert challenge_hash.hex() == (
        "6888853ce3ccfc3873360c51cfed40bceb44f74a263732a49c694caa03bdc1cf"
    )


def test_identifier_hashes_and_standard_metadata_are_full_hex() -> None:
    metadata = dict(build_session_metadata("session-abc", "phase1-sdk"))

    assert metadata[SESSION_ID_METADATA_KEY] == hash_identifier("session-abc")
    assert metadata[CLIENT_ID_METADATA_KEY] == hash_identifier("phase1-sdk")
    assert len(metadata[SESSION_ID_METADATA_KEY]) == 64
    assert len(metadata[CLIENT_ID_METADATA_KEY]) == 64
    assert "session-id" not in metadata
