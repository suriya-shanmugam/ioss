import asyncio
import time

import bootstrap  # noqa: F401
from config import get_config
from ioss_common.sqs import get_sqs_client
from ioss_common.workflow import AgentWorkMessage
from logger import setup_logging
from worker_service import process_work_message


def process_available_messages_once(sqs_client, config) -> int:
    response = sqs_client.receive_message(
        QueueUrl=config.sqs_agent_work_queue_url,
        MaxNumberOfMessages=1,
        WaitTimeSeconds=config.sqs_wait_time_seconds,
        VisibilityTimeout=config.sqs_visibility_timeout_seconds,
    )
    messages = response.get("Messages", [])

    for message in messages:
        try:
            work_message = AgentWorkMessage.model_validate_json(message["Body"])
            result = asyncio.run(process_work_message(work_message))
            sqs_client.send_message(
                QueueUrl=config.sqs_agent_results_queue_url,
                MessageBody=result.model_dump_json(exclude_none=True),
            )
            sqs_client.delete_message(
                QueueUrl=config.sqs_agent_work_queue_url,
                ReceiptHandle=message["ReceiptHandle"],
            )
        except Exception as exc:
            print(f"[IOSS Agent Queue Worker] Failed to process work item: {exc}")

    return len(messages)


def run_worker() -> None:
    config = get_config()
    if not config.sqs_agent_work_queue_url or not config.sqs_agent_results_queue_url:
        raise RuntimeError("SQS agent work/results queue URLs must be configured")

    setup_logging(config.log_level)
    sqs_client = get_sqs_client(config=config)
    print("[IOSS Agent Queue Worker] Starting SQS poll loop")

    while True:
        try:
            process_available_messages_once(sqs_client, config)
        except Exception as exc:
            print(f"[IOSS Agent Queue Worker] Poll loop error: {exc}")
            time.sleep(5)


if __name__ == "__main__":
    run_worker()
