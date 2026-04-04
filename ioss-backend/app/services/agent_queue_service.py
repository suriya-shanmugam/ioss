from typing import Any

from ioss_common.sqs import get_sqs_client
from ioss_common.workflow import AgentWorkMessage, IncidentStatus

from app.config import settings


def enqueue_agent_work(
    incident_id: str,
    step_id: str,
    status: str | IncidentStatus,
    attempt: int,
    dispatch_id: str,
    input_payload: Any | None = None,
    config=settings,
) -> str | None:
    if not config.SQS_AGENT_WORK_QUEUE_URL:
        raise RuntimeError("SQS_AGENT_WORK_QUEUE_URL must be configured for agent work dispatch")

    message = AgentWorkMessage(
        incident_id=incident_id,
        step_id=step_id,
        status=status,
        attempt=attempt,
        dispatch_id=dispatch_id,
        input_payload=input_payload or {},
    )
    response = get_sqs_client(config=config).send_message(
        QueueUrl=config.SQS_AGENT_WORK_QUEUE_URL,
        MessageBody=message.model_dump_json(),
    )
    return response.get("MessageId")
