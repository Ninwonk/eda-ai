from __future__ import annotations
import uuid
from dataclasses import dataclass


@dataclass
class CallIdentity:
    user_id: str | None
    client_id: str
    correlation_id: str
    tool_name: str = ""


def extract_identity_from_headers(headers: dict[str, str], trusted_proxy: bool = False) -> CallIdentity:
    """Extract caller identity from HTTP headers.

    Only trusts X-Client-Id and X-User-Id headers when trusted_proxy=True.
    Always generates a unique correlation_id.
    """
    correlation_id = str(uuid.uuid4())
    if trusted_proxy:
        client_id = (
            headers.get("x-client-id")
            or headers.get("X-Client-Id")
            or f"anonymous-{correlation_id[:8]}"
        )
        user_id = headers.get("x-user-id") or headers.get("X-User-Id") or None
    else:
        client_id = f"anonymous-{correlation_id[:8]}"
        user_id = None
    return CallIdentity(user_id=user_id, client_id=client_id, correlation_id=correlation_id)


def anonymous_identity(tool_name: str = "") -> CallIdentity:
    """Create anonymous identity for stdio mode."""
    cid = str(uuid.uuid4())
    return CallIdentity(user_id=None, client_id=f"stdio-{cid[:8]}", correlation_id=cid, tool_name=tool_name)
