import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

COMMON_ROOT = Path(__file__).resolve().parents[2] / "ioss-common"
if str(COMMON_ROOT) not in sys.path:
    sys.path.insert(0, str(COMMON_ROOT))


@pytest.fixture
def sample_claims():
    from app.models import AuthenticatedUser

    return AuthenticatedUser(
        sub="user-123",
        email="user@example.com",
        name="Example User",
    )


@pytest.fixture
def sample_incident():
    return {
        "incident_id": "inc-12345678",
        "created_at": "2026-04-02T10:00:00Z",
        "status": "new",
        "alert_name": "HighCPUUsage",
        "severity": "critical",
        "grafana_metadata": {
            "alert_key": "rule-123",
            "fingerprint": "abc123",
            "labels": {"alertname": "HighCPUUsage", "severity": "critical"},
            "annotations": {"summary": "CPU usage is high"},
        },
        "workflow_cycle_count": 1,
        "last_step_summary": "",
        "last_error": "",
        "insights": [],
        "actions": [],
        "resolution_summary": "",
        "notification_email_recipients": [],
        "notification_slack_channels": [],
    }


@pytest.fixture
def sample_webhook():
    from app.models import GrafanaWebhook

    return GrafanaWebhook.model_validate(
        {
            "receiver": "grafana",
            "status": "firing",
            "groupKey": "alert-group",
            "alerts": [
                {
                    "status": "firing",
                    "labels": {
                        "alertname": "HighCPUUsage",
                        "severity": "critical",
                        "namespace": "payments",
                        "pod": "payments-api-123",
                    },
                    "annotations": {
                        "summary": "CPU usage is high",
                        "description": "Pod CPU exceeded threshold",
                    },
                    "startsAt": "2026-04-02T10:00:00Z",
                    "fingerprint": "abc123",
                    "generatorURL": "https://example.grafana.net/alerting/grafana/efij9qevoi8lcd/view?orgId=1",
                }
            ],
        }
    )


@pytest.fixture
def stub_config():
    return SimpleNamespace(
        AWS_REGION="us-east-1",
        AWS_ACCESS_KEY_ID="test-access-key",
        AWS_SECRET_ACCESS_KEY="test-secret-key",
        FRONTEND_BASE_URL="https://frontend.example.com",
        EMAIL_PROVIDER="log",
        AWS_SES_FROM_EMAIL="alerts@example.com",
        AWS_SES_FROM_NAME="IOSS Alerts",
        EMAIL_NOTIFICATIONS_ENABLED=True,
        SLACK_NOTIFICATIONS_ENABLED=False,
        SLACK_BOT_TOKEN="xoxb-test-token",
        SLACK_API_BASE_URL="https://slack.com/api",
        NOTIFICATION_DELAY_SECONDS=60,
        NOTIFICATION_LEASE_SECONDS=180,
        SQS_NOTIFICATION_QUEUE_URL="https://sqs.example.com/queue",
        SQS_AGENT_WORK_QUEUE_URL="https://sqs.example.com/agent-work",
        SQS_AGENT_RESULTS_QUEUE_URL="https://sqs.example.com/agent-results",
        SQS_WAIT_TIME_SECONDS=20,
        SQS_VISIBILITY_TIMEOUT_SECONDS=120,
        AGENT_STEP_MAX_ATTEMPTS=1,
        AGENT_STEP_LEASE_SECONDS=180,
        AGENT_STEP_RETRY_DELAY_SECONDS=60,
    )
