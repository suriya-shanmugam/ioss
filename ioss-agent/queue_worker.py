import asyncio
import time

import bootstrap  # noqa: F401
from config import get_config
from ioss_common.sqs import get_sqs_client
from ioss_common.workflow import AgentWorkMessage
from langfuse_tracing import create_trace_details, current_trace_details, start_observation
from logger import setup_logging, worker_logger
from opentelemetry import trace
from opentelemetry.propagate import extract, inject
from tracing import setup_tracing
from worker_service import build_failed_result, process_work_message

tracer = trace.get_tracer(__name__)


def _attempt_root_span_name(work_message: AgentWorkMessage) -> str:
    stage_name = {
        "analyzing": "analyze",
        "executing": "execute",
        "verifying": "verify",
    }.get(work_message.status.value, work_message.status.value)
    return f"ioss.agent.{stage_name}.attempt"


def _log_message_received(message: dict) -> None:
    worker_logger.info(
        "Received agent work SQS message receipt_handle=%s body=%s",
        message["ReceiptHandle"],
        message["Body"],
    )


def _log_work_message_parsed(work_message: AgentWorkMessage) -> None:
    worker_logger.info(
        "Parsed agent work message incident_id=%s step_id=%s status=%s attempt=%s dispatch_id=%s",
        work_message.incident_id,
        work_message.step_id,
        work_message.status.value,
        work_message.attempt,
        work_message.dispatch_id,
    )


def _publish_result_message(sqs_client, config, result) -> None:
    message_body = result.model_dump_json(exclude_none=True)
    worker_logger.info(
        "Publishing agent result incident_id=%s step_id=%s status=%s attempt=%s dispatch_id=%s "
        "result_status=%s body=%s",
        result.incident_id,
        result.step_id,
        result.status.value,
        result.attempt,
        result.dispatch_id,
        result.result_status.value,
        message_body,
    )

    message_attributes = {}
    with tracer.start_as_current_span("_publish_result_message"):
        inject(message_attributes)
        sqs_message_attributes = {
            k: {"DataType": "String", "StringValue": v} for k, v in message_attributes.items()
        }

        response = sqs_client.send_message(
            QueueUrl=config.sqs_agent_results_queue_url,
            MessageBody=message_body,
            MessageAttributes=sqs_message_attributes,
        )

    worker_logger.info(
        "Published agent result incident_id=%s step_id=%s result_status=%s sqs_message_id=%s",
        result.incident_id,
        result.step_id,
        result.result_status.value,
        response.get("MessageId"),
    )


def _delete_work_message(sqs_client, config, message: dict) -> None:
    sqs_client.delete_message(
        QueueUrl=config.sqs_agent_work_queue_url,
        ReceiptHandle=message["ReceiptHandle"],
    )
    worker_logger.info(
        "Deleted agent work SQS message receipt_handle=%s",
        message["ReceiptHandle"],
    )


def _attach_trace_metadata(result):
    trace_id, trace_url = current_trace_details()
    if not trace_id and not trace_url:
        return result
    return result.model_copy(
        update={
            "langfuse_trace_id": trace_id,
            "langfuse_trace_url": trace_url,
        }
    )


def process_available_messages_once(sqs_client, config) -> int:
    response = sqs_client.receive_message(
        QueueUrl=config.sqs_agent_work_queue_url,
        MaxNumberOfMessages=1,
        WaitTimeSeconds=config.sqs_wait_time_seconds,
        VisibilityTimeout=config.sqs_visibility_timeout_seconds,
        MessageAttributeNames=["All"],
    )
    messages = response.get("Messages", [])

    for message in messages:
        _log_message_received(message)

        # Extract trace context
        message_attributes = message.get("MessageAttributes", {})
        extracted_attributes = {
            k: v["StringValue"]
            for k, v in message_attributes.items()
            if v.get("DataType") == "String"
        }
        context = extract(extracted_attributes)

        with tracer.start_as_current_span("process_sqs_message", context=context):
            work_message = None
            result = None
            try:
                work_message = AgentWorkMessage.model_validate_json(message["Body"])
                _log_work_message_parsed(work_message)
                attempt_trace_id, attempt_trace_url = create_trace_details(
                    seed=(
                        f"{work_message.incident_id}:{work_message.step_id}:"
                        f"{work_message.attempt}:{work_message.dispatch_id}"
                    )
                )
                with start_observation(
                    _attempt_root_span_name(work_message),
                    as_type="agent",
                    input_payload=work_message.model_dump(mode="json", exclude_none=True),
                    metadata={
                        "incident_id": work_message.incident_id,
                        "step_id": work_message.step_id,
                        "attempt": work_message.attempt,
                        "dispatch_id": work_message.dispatch_id,
                        "status": work_message.status.value,
                        "retry": work_message.attempt > 1,
                    },
                    trace_id=attempt_trace_id,
                    trace_url=attempt_trace_url,
                ):
                    try:
                        worker_logger.info(
                            "Processing agent work message incident_id=%s step_id=%s status=%s attempt=%s "
                            "dispatch_id=%s",
                            work_message.incident_id,
                            work_message.step_id,
                            work_message.status.value,
                            work_message.attempt,
                            work_message.dispatch_id,
                        )
                        result = asyncio.run(process_work_message(work_message))
                        result = _attach_trace_metadata(result)
                        worker_logger.info(
                            "Processed agent work message incident_id=%s step_id=%s status=%s attempt=%s "
                            "dispatch_id=%s result_status=%s",
                            result.incident_id,
                            result.step_id,
                            result.status.value,
                            result.attempt,
                            result.dispatch_id,
                            result.result_status.value,
                        )
                    except Exception as exc:
                        worker_logger.exception(
                            "Queue worker failed after parsing work message incident_id=%s step_id=%s "
                            "status=%s attempt=%s dispatch_id=%s",
                            work_message.incident_id,
                            work_message.step_id,
                            work_message.status.value,
                            work_message.attempt,
                            work_message.dispatch_id,
                        )
                        result = build_failed_result(
                            work_message,
                            worker_id="queue-worker",
                            started_at=None,
                            exc=exc,
                        )
                        result = _attach_trace_metadata(result)
                        worker_logger.info(
                            "Built fallback failed agent result incident_id=%s step_id=%s status=%s "
                            "attempt=%s dispatch_id=%s retryable=%s error_message=%s",
                            result.incident_id,
                            result.step_id,
                            result.status.value,
                            result.attempt,
                            result.dispatch_id,
                            bool(result.error_payload and result.error_payload.retryable),
                            result.error_payload.message if result.error_payload else "",
                        )
            except Exception as exc:
                if work_message is None:
                    worker_logger.exception(
                        "Failed to parse or prepare agent work message receipt_handle=%s body=%s",
                        message["ReceiptHandle"],
                        message["Body"],
                    )
                else:
                    worker_logger.exception(
                        "Unexpected queue worker error after parsing incident_id=%s step_id=%s status=%s "
                        "attempt=%s dispatch_id=%s error=%s",
                        work_message.incident_id,
                        work_message.step_id,
                        work_message.status.value,
                        work_message.attempt,
                        work_message.dispatch_id,
                        exc,
                    )

            try:
                if result is not None:
                    _publish_result_message(sqs_client, config, result)
                elif work_message is None:
                    worker_logger.warning(
                        "Dropping invalid agent work message after parse failure receipt_handle=%s",
                        message["ReceiptHandle"],
                    )
                else:
                    worker_logger.error(
                        "No result available for parsed work message incident_id=%s step_id=%s "
                        "status=%s attempt=%s dispatch_id=%s",
                        work_message.incident_id,
                        work_message.step_id,
                        work_message.status.value,
                        work_message.attempt,
                        work_message.dispatch_id,
                    )
            except Exception:
                if result is None:
                    worker_logger.exception(
                        "Failed after processing work message with no result to publish receipt_handle=%s",
                        message["ReceiptHandle"],
                    )
                else:
                    worker_logger.exception(
                        "Failed to publish agent result incident_id=%s step_id=%s status=%s attempt=%s "
                        "dispatch_id=%s result_status=%s",
                        result.incident_id,
                        result.step_id,
                        result.status.value,
                        result.attempt,
                        result.dispatch_id,
                        result.result_status.value,
                    )
            finally:
                try:
                    _delete_work_message(sqs_client, config, message)
                except Exception:
                    worker_logger.exception(
                        "Failed to delete agent work SQS message receipt_handle=%s",
                        message["ReceiptHandle"],
                    )

    return len(messages)


def run_worker() -> None:
    config = get_config()
    if not config.sqs_agent_work_queue_url or not config.sqs_agent_results_queue_url:
        raise RuntimeError("SQS agent work/results queue URLs must be configured")

    setup_logging(config.log_level)
    setup_tracing()
    sqs_client = get_sqs_client(config=config)
    worker_logger.info("[IOSS Agent Queue Worker] Starting SQS poll loop")

    while True:
        try:
            process_available_messages_once(sqs_client, config)
        except Exception as exc:
            worker_logger.exception("[IOSS Agent Queue Worker] Poll loop error: %s", exc)
            time.sleep(5)


if __name__ == "__main__":
    run_worker()
