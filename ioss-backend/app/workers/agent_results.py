import time

from app.config import settings
from app.models.schemas import AgentResultMessage
from app.services.agent_workflow_service import process_agent_result_message
from app.services.sqs_service import get_sqs_client


def _process_message(message: dict) -> None:
    process_agent_result_message(AgentResultMessage.model_validate_json(message["Body"]))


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
            _process_message(message)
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
