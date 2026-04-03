from app.config import settings
from app.models.schemas import AgentWorkMessage, IncidentStatus
from app.services.sqs_service import get_sqs_client


def enqueue_agent_work(
    incident_id: str,
    step_id: str,
    status: str | IncidentStatus,
    attempt: int,
    config=settings,
) -> str | None:
    if not config.SQS_AGENT_WORK_QUEUE_URL:
        raise RuntimeError("SQS_AGENT_WORK_QUEUE_URL must be configured for agent work dispatch")

    message = AgentWorkMessage(
        incident_id=incident_id,
        step_id=step_id,
        status=status,
        attempt=attempt,
    )
    response = get_sqs_client(config=config).send_message(
        QueueUrl=config.SQS_AGENT_WORK_QUEUE_URL,
        MessageBody=message.model_dump_json(),
    )
    return response.get("MessageId")
