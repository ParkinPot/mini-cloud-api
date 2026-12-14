"""API key authentication."""

import hashlib
import hmac

from fastapi import Request, Security
from fastapi.security import APIKeyHeader

from app.errors import Unauthorized

header = APIKeyHeader(name="X-API-Key", auto_error=False)


def digest(key: str) -> bytes:
    return hashlib.sha256(key.encode()).digest()


def require_api_key(request: Request, key: str | None = Security(header)) -> str:
    """Return who is calling, as recorded in the audit log. The key itself is never stored."""
    expected: bytes = request.app.state.key_digest
    # Comparing fixed-length digests in constant time leaks neither content nor length.
    if key is None or not hmac.compare_digest(digest(key), expected):
        raise Unauthorized()
    return "key:" + expected.hex()[:8]
