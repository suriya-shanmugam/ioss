import time

from ioss_common.sqs import get_sqs_client

from app.config import settings
from app.services.agent_workflow_service import (
    AgentResultProcessingOutcome,
    AgentResultProcessingResult,
    _validate_agent_result_message,
    process_agent_result_message,
    process_agent_result_message_with_details,
)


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
    )
    messages = response.get("Messages", [])

    for message in messages:
        try:
            result = _process_message_with_details(message)
            sqs_client.delete_message(
                QueueUrl=config.SQS_AGENT_RESULTS_QUEUE_URL,
                ReceiptHandle=message["ReceiptHandle"],
            )
            if result.outcome != AgentResultProcessingOutcome.APPLIED:
                print(
                    "[Agent Results Worker] Acknowledged non-actionable message "
                    f"as {result.outcome.value} for receipt {message['ReceiptHandle']}: "
                    f"{result.reason or 'no_reason_provided'}"
                )
        except ValueError as exc:
            print(f"[Agent Results Worker] Dropping invalid message: {exc}")
            sqs_client.delete_message(
                QueueUrl=config.SQS_AGENT_RESULTS_QUEUE_URL,
                ReceiptHandle=message["ReceiptHandle"],
            )
        except Exception as exc:
            print(f"[Agent Results Worker] Failed to process message: {exc}")

    return len(messages)


def run_worker() -> None:
    if not settings.SQS_AGENT_RESULTS_QUEUE_URL:
        raise RuntimeError(
            "SQS_AGENT_RESULTS_QUEUE_URL must be configured for the agent results worker"
        )

    sqs_client = get_sqs_client(config=settings)
    print("[Agent Results Worker] Starting SQS poll loop")

    while True:
        try:
            process_available_messages_once(sqs_client, config=settings)
        except Exception as exc:
            print(f"[Agent Results Worker] Poll loop error: {exc}")
            time.sleep(5)


if __name__ == "__main__":
    run_worker()
