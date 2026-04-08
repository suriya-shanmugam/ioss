from functools import lru_cache
from typing import Any, Dict

import jwt
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from jwt import InvalidTokenError, PyJWKClient

from app.config import settings
from app.models import AuthenticatedUser

bearer_scheme = HTTPBearer(auto_error=True)


class CognitoJWTVerifier:
    def __init__(self, region: str, user_pool_id: str, client_id: str):
        self.region = region
        self.user_pool_id = user_pool_id
        self.client_id = client_id
        self.issuer = f"https://cognito-idp.{region}.amazonaws.com/{user_pool_id}"
        self.jwks_client = PyJWKClient(f"{self.issuer}/.well-known/jwks.json")

    def verify_token(self, token: str) -> Dict[str, Any]:
        signing_key = self.jwks_client.get_signing_key_from_jwt(token)
        claims = jwt.decode(
            token,
            signing_key.key,
            algorithms=["RS256"],
            issuer=self.issuer,
            options={
                "require": ["exp", "iat", "iss", "token_use"],
                "verify_aud": False,
            },
        )

        token_use = claims.get("token_use")
        if token_use == "access":
            if claims.get("client_id") != self.client_id:
                raise HTTPException(
                    status_code=status.HTTP_401_UNAUTHORIZED,
                    detail="Token client_id does not match this application",
                )
            return claims

        if token_use == "id":
            if claims.get("aud") != self.client_id:
                raise HTTPException(
                    status_code=status.HTTP_401_UNAUTHORIZED,
                    detail="Token audience does not match this application",
                )
            return claims

        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Expected Cognito access or ID token",
        )

    def verify_access_token(self, token: str) -> Dict[str, Any]:
        claims = self.verify_token(token)
        if claims.get("token_use") != "access":
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Expected Cognito access token",
            )
        return claims


@lru_cache()
def get_jwt_verifier() -> CognitoJWTVerifier:
    if (
        not settings.COGNITO_REGION
        or not settings.COGNITO_USER_POOL_ID
        or not settings.COGNITO_USER_POOL_CLIENT_ID
    ):
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Cognito JWT verification is not configured",
        )

    return CognitoJWTVerifier(
        region=settings.COGNITO_REGION,
        user_pool_id=settings.COGNITO_USER_POOL_ID,
        client_id=settings.COGNITO_USER_POOL_CLIENT_ID,
    )


def get_current_user(
    credentials: HTTPAuthorizationCredentials = Depends(bearer_scheme),
) -> AuthenticatedUser:
    verifier = get_jwt_verifier()

    try:
        return AuthenticatedUser.model_validate(verifier.verify_token(credentials.credentials))
    except HTTPException:
        raise
    except InvalidTokenError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid token",
        ) from exc
