import os
from functools import lru_cache
from typing import List


class Settings:
    """Application settings loaded from environment variables."""

    # AWS / DynamoDB Settings
    AWS_REGION: str = os.getenv("AWS_REGION", "us-east-1")
    DYNAMODB_TABLE_NAME: str = os.getenv("DYNAMODB_TABLE_NAME", "Incidents")
    USERS_TABLE_NAME: str = os.getenv("USERS_TABLE_NAME", "Users")
    DYNAMODB_ENDPOINT_URL: str = os.getenv("DYNAMODB_ENDPOINT_URL", "")  # For LocalStack

    # AWS Credentials (optional - can use IAM roles in production)
    AWS_ACCESS_KEY_ID: str = os.getenv("AWS_ACCESS_KEY_ID", "")
    AWS_SECRET_ACCESS_KEY: str = os.getenv("AWS_SECRET_ACCESS_KEY", "")

    # Server Settings
    HOST: str = os.getenv("HOST", "0.0.0.0")
    PORT: int = int(os.getenv("PORT", "8000"))
    ROOT_PATH: str = os.getenv("ROOT_PATH", "")  # For ingress prefix (e.g., "/api")

    # CORS Settings
    CORS_ORIGINS: List[str] = os.getenv(
        "CORS_ORIGINS", "http://localhost:5173,http://localhost:3000"
    ).split(",")

    # Cognito JWT Verification Settings
    COGNITO_REGION: str = os.getenv("COGNITO_REGION", "")
    COGNITO_USER_POOL_ID: str = os.getenv("COGNITO_USER_POOL_ID", "")
    COGNITO_USER_POOL_CLIENT_ID: str = os.getenv("COGNITO_USER_POOL_CLIENT_ID", "")

    # Agent Service Settings
    AGENT_SERVICE_URL: str = os.getenv("AGENT_SERVICE_URL", "http://localhost:8001")
    AGENT_SERVICE_TIMEOUT: int = int(os.getenv("AGENT_SERVICE_TIMEOUT", "60"))
    AGENT_REMEDIATE_ON_ALERT: bool = os.getenv("AGENT_REMEDIATE_ON_ALERT", "false").lower() in (
        "1",
        "true",
        "yes",
    )
    AGENT_REMEDIATION_NAMESPACE: str = os.getenv("AGENT_REMEDIATION_NAMESPACE", "").strip()


@lru_cache()
def get_settings() -> Settings:
    """Returns cached settings instance."""
    return Settings()


# Export singleton instance
settings = get_settings()
