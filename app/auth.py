import asyncio
import time
from dataclasses import dataclass

import httpx
import jwt
from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

bearer_scheme = HTTPBearer(auto_error=False)


@dataclass(slots=True)
class AuthContext:
    claims: dict
    token: str


class JwksVerifier:
    MIN_REFRESH_INTERVAL = 2.0

    def __init__(self, jwks_url: str, issuer: str,
                 transport: httpx.AsyncBaseTransport | None = None):
        self._jwks_url = jwks_url
        self._issuer = issuer
        self._http = httpx.AsyncClient(timeout=5.0, transport=transport)
        self._lock = asyncio.Lock()
        self._keys: dict[str, jwt.PyJWK] = {}
        self._last_refresh = 0.0

    async def aclose(self) -> None:
        await self._http.aclose()

    async def _refresh(self, force: bool = False) -> None:
        now = time.monotonic()
        if not force and self._keys and (now - self._last_refresh) < self.MIN_REFRESH_INTERVAL:
            return
        try:
            res = await self._http.get(self._jwks_url)
            res.raise_for_status()
            jwks = jwt.PyJWKSet.from_dict(res.json())
        except (httpx.HTTPError, ValueError, jwt.PyJWTError) as e:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="unable to fetch JWKS",
                headers={"WWW-Authenticate": "Bearer"},
            ) from e
        self._keys = {k.key_id: k for k in jwks.keys if k.key_id}
        self._last_refresh = now

    async def _get_key(self, kid: str):
        key = self._keys.get(kid)
        if key:
            return key.key
        async with self._lock:
            key = self._keys.get(kid)
            if key:
                return key.key
            await self._refresh(force=(not self._keys))
            key = self._keys.get(kid)
            if not key and (time.monotonic() - self._last_refresh) >= self.MIN_REFRESH_INTERVAL:
                await self._refresh(force=True)
                key = self._keys.get(kid)
        if not key:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="unknown signing key",
                headers={"WWW-Authenticate": "Bearer"},
            )
        return key.key

    async def verify(self, token: str) -> dict:
        try:
            header = jwt.get_unverified_header(token)
        except jwt.PyJWTError as e:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="invalid token header",
                headers={"WWW-Authenticate": "Bearer"},
            ) from e

        kid = header.get("kid")
        if not kid:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="missing kid in token header",
                headers={"WWW-Authenticate": "Bearer"},
            )

        public_key = await self._get_key(kid)
        try:
            return jwt.decode(
                token,
                public_key,
                algorithms=["RS256"],
                issuer=self._issuer,
                options={"verify_aud": False},
            )
        except jwt.PyJWTError as e:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail=f"invalid token: {e}",
                headers={"WWW-Authenticate": "Bearer"},
            ) from e


async def require_jwt(
    request: Request,
    creds: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
) -> AuthContext:
    if not creds or creds.scheme.lower() != "bearer" or not creds.credentials:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="missing bearer token",
            headers={"WWW-Authenticate": "Bearer"},
        )
    verifier: JwksVerifier = request.app.state.jwks
    claims = await verifier.verify(creds.credentials)
    return AuthContext(claims=claims, token=creds.credentials)
