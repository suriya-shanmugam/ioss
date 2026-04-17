import os
from datetime import datetime, timedelta, timezone
from functools import lru_cache
from typing import List


class Settings:
    """Application settings loaded from environment variables."""

    SLACK_API_BASE_URL: str = "https://slack.com/api"

    # AWS / DynamoDB Settings
    AWS_REGION: str = os.getenv("AWS_REGION", "us-east-1")
    DYNAMODB_TABLE_NAME: str = os.getenv("DYNAMODB_TABLE_NAME", "Incidents")
    INCIDENT_STEPS_TABLE_NAME: str = os.getenv("INCIDENT_STEPS_TABLE_NAME", "IncidentSteps")
    INCIDENT_STEP_ATTEMPTS_TABLE_NAME: str = os.getenv(
        "INCIDENT_STEP_ATTEMPTS_TABLE_NAME", "IncidentStepAttempts"
    )
    USERS_TABLE_NAME: str = os.getenv("USERS_TABLE_NAME", "Users")
    TEAMS_TABLE_NAME: str = os.getenv("TEAMS_TABLE_NAME", "Teams")
    TEAM_MEMBERSHIPS_TABLE_NAME: str = os.getenv("TEAM_MEMBERSHIPS_TABLE_NAME", "TeamMemberships")
    GRAFANA_ALERT_CATALOG_TABLE_NAME: str = os.getenv(
        "GRAFANA_ALERT_CATALOG_TABLE_NAME", "GrafanaAlertCatalog"
    )
    ALERT_OWNERSHIPS_TABLE_NAME: str = os.getenv("ALERT_OWNERSHIPS_TABLE_NAME", "AlertOwnerships")
    DYNAMODB_ENDPOINT_URL: str = os.getenv("DYNAMODB_ENDPOINT_URL", "")  # For LocalStack

    # AWS Credentials (optional - can use IAM roles in production)
    AWS_ACCESS_KEY_ID: str = os.getenv("AWS_ACCESS_KEY_ID", "")
    AWS_SECRET_ACCESS_KEY: str = os.getenv("AWS_SECRET_ACCESS_KEY", "")

    # Server Settings
    HOST: str = os.getenv("HOST", "0.0.0.0")
    PORT: int = int(os.getenv("PORT", "8000"))
    ROOT_PATH: str = os.getenv("ROOT_PATH", "")  # For ingress prefix (e.g., "/api")
    LOG_HEALTH_CHECKS: bool = os.getenv("LOG_HEALTH_CHECKS", "false").lower() == "true"
    SLOW_REQUEST_LOG_THRESHOLD_MS: int = int(os.getenv("SLOW_REQUEST_LOG_THRESHOLD_MS", "1000"))

    # CORS Settings
    CORS_ORIGINS: List[str] = os.getenv(
        "CORS_ORIGINS", "http://localhost:5173,http://localhost:3000"
    ).split(",")

    # Cognito JWT Verification Settings
    COGNITO_REGION: str = os.getenv("COGNITO_REGION", "")
    COGNITO_USER_POOL_ID: str = os.getenv("COGNITO_USER_POOL_ID", "")
    COGNITO_USER_POOL_CLIENT_ID: str = os.getenv("COGNITO_USER_POOL_CLIENT_ID", "")

    # Grafana API Settings
    GRAFANA_MCP_URL: str = os.getenv("GRAFANA_MCP_URL", "")
    GRAFANA_MCP_API_KEY: str = os.getenv("GRAFANA_MCP_API_KEY", "")

    # Email Notification Settings
    EMAIL_NOTIFICATIONS_ENABLED: bool = (
        os.getenv("EMAIL_NOTIFICATIONS_ENABLED", "false").lower() == "true"
    )
    SLACK_NOTIFICATIONS_ENABLED: bool = (
        os.getenv("SLACK_NOTIFICATIONS_ENABLED", "false").lower() == "true"
    )
    EMAIL_PROVIDER: str = os.getenv("EMAIL_PROVIDER", "log")
    SLACK_BOT_TOKEN: str = os.getenv("SLACK_BOT_TOKEN", "")
    NOTIFICATION_DELAY_SECONDS: int = int(os.getenv("NOTIFICATION_DELAY_SECONDS", "60"))
    FRONTEND_BASE_URL: str = os.getenv("FRONTEND_BASE_URL", "")
    AWS_SES_FROM_EMAIL: str = os.getenv("AWS_SES_FROM_EMAIL", "")
    AWS_SES_FROM_NAME: str = os.getenv("AWS_SES_FROM_NAME", "")

    # SQS Settings
    SQS_NOTIFICATION_QUEUE_URL: str = os.getenv("SQS_NOTIFICATION_QUEUE_URL", "")
    SQS_AGENT_WORK_QUEUE_URL: str = os.getenv("SQS_AGENT_WORK_QUEUE_URL", "")
    SQS_AGENT_RESULTS_QUEUE_URL: str = os.getenv("SQS_AGENT_RESULTS_QUEUE_URL", "")
    SQS_WAIT_TIME_SECONDS: int = int(os.getenv("SQS_WAIT_TIME_SECONDS", "20"))
    SQS_VISIBILITY_TIMEOUT_SECONDS: int = int(os.getenv("SQS_VISIBILITY_TIMEOUT_SECONDS", "120"))
    AGENT_SCHEDULER_POLL_SECONDS: int = int(os.getenv("AGENT_SCHEDULER_POLL_SECONDS", "30"))
    AGENT_STEP_MAX_ATTEMPTS: int = int(os.getenv("AGENT_STEP_MAX_ATTEMPTS", "1"))
    AGENT_STEP_LEASE_SECONDS: int = int(os.getenv("AGENT_STEP_LEASE_SECONDS", "180"))
    AGENT_STEP_RETRY_DELAY_SECONDS: int = int(os.getenv("AGENT_STEP_RETRY_DELAY_SECONDS", "60"))
    NOTIFICATION_LEASE_SECONDS: int = int(os.getenv("NOTIFICATION_LEASE_SECONDS", "180"))

    # Redis event stream settings
    REDIS_URL: str = os.getenv("REDIS_URL", "")
    REDIS_STREAM_INCIDENT_EVENTS: str = os.getenv("REDIS_STREAM_INCIDENT_EVENTS", "incident-events")
    REDIS_STREAM_MAXLEN: int = int(os.getenv("REDIS_STREAM_MAXLEN", "10000"))
    REDIS_PUBLISH_EVENTS_ENABLED: bool = (
        os.getenv("REDIS_PUBLISH_EVENTS_ENABLED", "false").lower() == "true"
    )
    SSE_HEARTBEAT_SECONDS: int = int(os.getenv("SSE_HEARTBEAT_SECONDS", "15"))
    SSE_CLIENT_QUEUE_SIZE: int = int(os.getenv("SSE_CLIENT_QUEUE_SIZE", "100"))
    SSE_REPLAY_MAX_EVENTS: int = int(os.getenv("SSE_REPLAY_MAX_EVENTS", "500"))

    def notification_lease_expires_at(self) -> str:
        return (
            (datetime.now(timezone.utc) + timedelta(seconds=self.NOTIFICATION_LEASE_SECONDS))
            .isoformat()
            .replace("+00:00", "Z")
        )


@lru_cache()
def get_settings() -> Settings:
    """Returns cached settings instance."""
    return Settings()


# Export singleton instance
settings = get_settings()
