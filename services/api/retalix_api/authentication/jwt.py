"""Verification of Supabase Auth access tokens.

The backend never trusts a user id sent by the client: the caller's identity is the `sub` claim of a token
whose signature, expiry, audience and (when configured) issuer have been verified here.

Supported key types
* HS256 with the project's JWT secret (Supabase legacy JWT secret; local `supabase start`).
* Asymmetric keys (ES256 / RS256) published at `<SUPABASE_URL>/auth/v1/.well-known/jwks.json`.
"""
from __future__ import annotations

import uuid
from dataclasses import dataclass
from functools import lru_cache
from typing import Any

import jwt

from ..core.config import Settings
from ..core.errors import ServiceUnavailableError, UnauthorizedError

ASYMMETRIC_ALGORITHMS = ["ES256", "RS256"]


@dataclass(frozen=True)
class VerifiedToken:
    user_id: uuid.UUID
    claims: dict[str, Any]


@lru_cache(maxsize=4)
def _jwks_client(url: str) -> jwt.PyJWKClient:
    return jwt.PyJWKClient(url, cache_keys=True, lifespan=3600, timeout=5)


class TokenVerifier:
    def __init__(self, settings: Settings):
        self.settings = settings
        if not settings.supabase_jwt_secret and not settings.jwks_url:
            raise ServiceUnavailableError("authentication is not configured")

    def _key_and_algorithms(self, token: str) -> tuple[Any, list[str]]:
        try:
            header = jwt.get_unverified_header(token)
        except jwt.PyJWTError as err:
            raise UnauthorizedError("Malformed access token.") from err
        algorithm = header.get("alg")
        if algorithm == "HS256":
            if not self.settings.supabase_jwt_secret:
                raise UnauthorizedError("Unsupported token signature.")
            return self.settings.supabase_jwt_secret.get_secret_value(), ["HS256"]
        if algorithm in ASYMMETRIC_ALGORITHMS and self.settings.jwks_url:
            try:
                return _jwks_client(self.settings.jwks_url).get_signing_key_from_jwt(token).key, [algorithm]
            except jwt.PyJWKClientConnectionError as err:
                raise ServiceUnavailableError("Signing keys are temporarily unavailable.") from err
            except jwt.PyJWTError as err:
                raise UnauthorizedError("Unknown signing key.") from err
        raise UnauthorizedError("Unsupported token signature.")

    def verify(self, token: str) -> VerifiedToken:
        key, algorithms = self._key_and_algorithms(token)
        options = {"require": ["exp", "sub", "aud"]}
        issuer = self.settings.jwt_issuer
        try:
            claims = jwt.decode(token, key, algorithms=algorithms, audience=self.settings.supabase_jwt_audience,
                                issuer=issuer, options=options, leeway=10)
        except jwt.ExpiredSignatureError as err:
            raise UnauthorizedError("Access token has expired.") from err
        except jwt.PyJWTError as err:
            raise UnauthorizedError("Invalid access token.") from err
        if claims.get("role") != "authenticated":
            raise UnauthorizedError("Token is not a signed-in user session.")
        try:
            user_id = uuid.UUID(str(claims["sub"]))
        except ValueError as err:
            raise UnauthorizedError("Invalid token subject.") from err
        return VerifiedToken(user_id=user_id, claims=claims)
