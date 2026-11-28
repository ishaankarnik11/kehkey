"""Authentication, kept apart from the API routes.

Today this is one shared token. Per-device revocable tokens can replace
`is_authorized` later without touching the endpoints.
"""

import hmac

from .config import Settings


def is_authorized(authorization_header: str | None, settings: Settings) -> bool:
    if not settings.token or not authorization_header:
        return False
    scheme, _, supplied = authorization_header.partition(" ")
    if scheme.lower() != "bearer":
        return False
    return hmac.compare_digest(supplied.strip().encode(), settings.token.encode())
