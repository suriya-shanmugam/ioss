import logging

from ioss_common.sqs import get_sqs_client
from ioss_common.workflow import AgentWorkMessage, IncidentStatus, StepInputPayload
from opentelemetry import trace
from opentelemetry.propagate import inject

from app.config import settings

logger = logging.getLogger(__name__)
tracer = trace.get_tracer(__name__)


def enqueue_agent_work(
    incident_id: str,
    step_id: str,
    status: IncidentStatus,
    attempt: int,
    dispatch_id: str,
    input_payload: StepInputPayload,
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
        input_payload=input_payload,
    )
    message_body = message.model_dump_json()
    logger.info(
        "Enqueuing agent work incident_id=%s step_id=%s status=%s attempt=%s dispatch_id=%s body=%s",
        incident_id,
        step_id,
        message.status.value,
        attempt,
        dispatch_id,
        message_body,
    )

    message_attributes = {}
    with tracer.start_as_current_span("enqueue_agent_work") as span:
        span.set_attribute("incident.id", incident_id)
        span.set_attribute("incident.step_id", step_id)
        span.set_attribute("incident.status", status.value)

        # Inject trace context into message attributes
        inject(message_attributes)
        sqs_message_attributes = {
            k: {"DataType": "String", "StringValue": v} for k, v in message_attributes.items()
        }

        response = get_sqs_client(config=config).send_message(
            QueueUrl=config.SQS_AGENT_WORK_QUEUE_URL,
            MessageBody=message_body,
            MessageAttributes=sqs_message_attributes,
        )
    logger.info(
        "Enqueued agent work incident_id=%s step_id=%s status=%s attempt=%s dispatch_id=%s "
        "sqs_message_id=%s",
        incident_id,
        step_id,
        message.status.value,
        attempt,
        dispatch_id,
        response.get("MessageId"),
    )
    return response.get("MessageId")
