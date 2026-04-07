import logging
import time

from ioss_common.sqs import get_sqs_client
from opentelemetry import trace
from opentelemetry.propagate import extract

from app.config import settings
from app.logging_setup import configure_logging
from app.services.agent_workflow_service import (
    AgentResultProcessingOutcome,
    AgentResultProcessingResult,
    _validate_agent_result_message,
    process_agent_result_message,
    process_agent_result_message_with_details,
)
from app.tracing import setup_tracing

logger = logging.getLogger(__name__)
tracer = trace.get_tracer(__name__)


def _process_message(message: dict) -> AgentResultProcessingOutcome:
    return process_agent_result_message(_validate_agent_result_message(message["Body"]))


def _process_message_with_details(message: dict) -> AgentResultProcessingResult:
    return process_agent_result_message_with_details(
        _validate_agent_result_message(message["Body"])
    )


def process_available_messages_once(sqs_client, config=settings) -> int:
    response = sqs_client.receive_message(
        QueueUrl=config.SQS_AGENT_RESULTS_QUEUE_URL,
        MaxNumberOfMessages=1,
        WaitTimeSeconds=config.SQS_WAIT_TIME_SECONDS,
        VisibilityTimeout=config.SQS_VISIBILITY_TIMEOUT_SECONDS,
        MessageAttributeNames=["All"],
    )
    messages = response.get("Messages", [])

    for message in messages:
        logger.info(
            "Received agent result SQS message receipt_handle=%s body=%s",
            message["ReceiptHandle"],
            message["Body"],
        )

        message_attributes = message.get("MessageAttributes", {})
        extracted_attributes = {
            k: v["StringValue"]
            for k, v in message_attributes.items()
            if v.get("DataType") == "String"
        }
        context = extract(extracted_attributes)

        with tracer.start_as_current_span("process_result_message", context=context):
            try:
                result = _process_message_with_details(message)
                logger.info(
                    "Processed agent result SQS message receipt_handle=%s outcome=%s reason=%s",
                    message["ReceiptHandle"],
                    result.outcome.value,
                    result.reason or "none",
                )
                sqs_client.delete_message(
                    QueueUrl=config.SQS_AGENT_RESULTS_QUEUE_URL,
                    ReceiptHandle=message["ReceiptHandle"],
                )
                logger.info(
                    "Deleted agent result SQS message receipt_handle=%s",
                    message["ReceiptHandle"],
                )
                if result.outcome != AgentResultProcessingOutcome.APPLIED:
                    logger.info(
                        "Acknowledged non-actionable agent result receipt_handle=%s outcome=%s "
                        "reason=%s",
                        message["ReceiptHandle"],
                        result.outcome.value,
                        result.reason or "no_reason_provided",
                    )
            except ValueError as exc:
                logger.warning(
                    "Dropping invalid agent result receipt_handle=%s error=%s body=%s",
                    message["ReceiptHandle"],
                    exc,
                    message["Body"],
                )
                sqs_client.delete_message(
                    QueueUrl=config.SQS_AGENT_RESULTS_QUEUE_URL,
                    ReceiptHandle=message["ReceiptHandle"],
                )
                logger.info(
                    "Deleted invalid agent result SQS message receipt_handle=%s",
                    message["ReceiptHandle"],
                )
            except Exception as exc:
                logger.exception(
                    "Failed to process agent result receipt_handle=%s body=%s error=%s",
                    message["ReceiptHandle"],
                    message["Body"],
                    exc,
                )

    return len(messages)


def run_worker() -> None:
    configure_logging()
    setup_tracing()
    if not settings.SQS_AGENT_RESULTS_QUEUE_URL:
        raise RuntimeError(
            "SQS_AGENT_RESULTS_QUEUE_URL must be configured for the agent results worker"
        )

    sqs_client = get_sqs_client(config=settings)
    logger.info("Starting agent results SQS poll loop")

    while True:
        try:
            process_available_messages_once(sqs_client, config=settings)
        except Exception as exc:
            logger.exception("Agent results poll loop error: %s", exc)
            time.sleep(5)


if __name__ == "__main__":
    run_worker()
