import json
import socket
from datetime import datetime

import bootstrap  # noqa: F401
from agents import get_supervisor_llm
from analysis_runner import (
    build_analysis_task,
    build_context_from_input,
    build_execution_task,
    build_verification_task,
    get_diagnosis_context,
    run_graph_task,
)
from ioss_common.workflow import (
    AgentResultErrorPayload,
    AgentResultStatus,
    AgentWorkMessage,
    AnalyzeAgentResultMessage,
    AnalyzeResultPayload,
    DiagnosisContextPayload,
    ExecuteAgentResultMessage,
    ExecuteResultPayload,
    ExecutionRequestPayload,
    IncidentStatus,
    VerifyAgentResultMessage,
    VerifyResultPayload,
)
from logger import api_logger
from retryability import NonRetryableWorkflowError, is_retryable_error


def _now_iso() -> str:
    return datetime.utcnow().isoformat() + "Z"


async def process_work_message(message: AgentWorkMessage):
    started_at = _now_iso()
    worker_id = socket.gethostname()

    try:
        if message.status is IncidentStatus.ANALYZING:
            result = await _process_analyze(message, worker_id, started_at)
        elif message.status is IncidentStatus.EXECUTING:
            result = await _process_execute(message, worker_id, started_at)
        elif message.status is IncidentStatus.VERIFYING:
            result = await _process_verify(message, worker_id, started_at)
        else:
            raise NonRetryableWorkflowError(f"Unsupported work status: {message.status.value}")
    except Exception as exc:
        api_logger.error(f"Agent work failed for step {message.step_id}: {exc}")
        return build_failed_result(message, worker_id, started_at, exc)

    return result


async def _process_analyze(
    message: AgentWorkMessage, worker_id: str, started_at: str
) -> AnalyzeAgentResultMessage:
    context = build_context_from_input(message.input_payload, message.status.value)
    investigation = await run_graph_task(build_analysis_task(context), context)
    decision_payload = await _structured_decide(
        AnalyzeResultPayload,
        f"""You are deciding the next coarse workflow step for an incident investigation.

Current stage: analyzing

Investigation summary:
{investigation["resolution_summary"]}

Insights JSON:
```json
{json.dumps(investigation["insights"], indent=2, default=str)}
```

Rules:
- Choose `execute` only when the diagnosis is strong enough to hand off to remediation.
- Choose `resolve` when the issue appears resolved already or no remediation is needed.
- Choose `escalate` when no safe or concrete automated next action is available.
- If you choose `execute`, populate diagnosis_context with incident_summary, scope, hypothesis, evidence, and candidate_targets.
- Keep `summary` concise and operator-facing.
""",
    )
    return AnalyzeAgentResultMessage(
        incident_id=message.incident_id,
        step_id=message.step_id,
        status=IncidentStatus.ANALYZING,
        attempt=message.attempt,
        dispatch_id=message.dispatch_id,
        result_status=AgentResultStatus.COMPLETED,
        worker_id=worker_id,
        started_at=started_at,
        finished_at=_now_iso(),
        result_payload=decision_payload.model_copy(
            update={
                "data": {
                    "insights": investigation["insights"],
                    **(decision_payload.data or {}),
                }
            }
        ),
    )


async def _process_execute(
    message: AgentWorkMessage, worker_id: str, started_at: str
) -> ExecuteAgentResultMessage:
    diagnosis_context = get_diagnosis_context(message.input_payload)
    if not diagnosis_context:
        raise NonRetryableWorkflowError("execution stage requires diagnosis_context")

    typed_diagnosis_context = DiagnosisContextPayload.model_validate(diagnosis_context)
    execution_payload = await _structured_decide(
        ExecutionRequestPayload,
        f"""You are selecting one concrete Kubernetes remediation action from a diagnosis handoff.

Diagnosis context:
```json
{json.dumps(typed_diagnosis_context.model_dump(mode="json", exclude_none=True), indent=2, default=str)}
```

Rules:
- Return exactly one concrete Kubernetes remediation action.
- Choose the safest action that directly addresses the diagnosis.
- Use only parameters grounded in the diagnosis context.
- Prefer namespaced workload actions over node-wide actions when both are plausible.
""",
    )

    context = build_context_from_input(message.input_payload, message.status.value)
    execution = await run_graph_task(
        build_execution_task(
            context,
            typed_diagnosis_context,
            execution_payload.model_dump(mode="json", exclude_none=True),
        ),
        context,
    )
    decision_payload = await _structured_decide(
        ExecuteResultPayload,
        f"""You are evaluating the result of a remediation execution stage.

Requested action:
```json
{json.dumps(execution_payload.model_dump(mode="json", exclude_none=True), indent=2, default=str)}
```

Execution summary:
{execution["resolution_summary"]}

Insights JSON:
```json
{json.dumps(execution["insights"], indent=2, default=str)}
```

Rules:
- Choose `verify` if the action was attempted or completed and the next step should be explicit verification.
- Choose `escalate` if the action could not be executed safely or clearly failed in a way automation should stop on.
""",
    )
    return ExecuteAgentResultMessage(
        incident_id=message.incident_id,
        step_id=message.step_id,
        status=IncidentStatus.EXECUTING,
        attempt=message.attempt,
        dispatch_id=message.dispatch_id,
        result_status=AgentResultStatus.COMPLETED,
        worker_id=worker_id,
        started_at=started_at,
        finished_at=_now_iso(),
        result_payload=decision_payload.model_copy(
            update={
                "data": {
                    "insights": execution["insights"],
                    "diagnosis_context": typed_diagnosis_context.model_dump(
                        mode="json", exclude_none=True
                    ),
                    "execution_payload": execution_payload.model_dump(
                        mode="json", exclude_none=True
                    ),
                    **(decision_payload.data or {}),
                }
            }
        ),
    )


async def _process_verify(
    message: AgentWorkMessage, worker_id: str, started_at: str
) -> VerifyAgentResultMessage:
    context = build_context_from_input(message.input_payload, message.status.value)
    verification = await run_graph_task(build_verification_task(context), context)
    decision_payload = await _structured_decide(
        VerifyResultPayload,
        f"""You are deciding the next coarse workflow step after verification.

Verification summary:
{verification["resolution_summary"]}

Insights JSON:
```json
{json.dumps(verification["insights"], indent=2, default=str)}
```

Rules:
- Choose `resolve` if evidence shows the issue is mitigated.
- Choose `reanalyze` if the issue persists but another investigation loop could help.
- Choose `escalate` if automation should stop because the path is unclear or unsafe.
""",
    )
    return VerifyAgentResultMessage(
        incident_id=message.incident_id,
        step_id=message.step_id,
        status=IncidentStatus.VERIFYING,
        attempt=message.attempt,
        dispatch_id=message.dispatch_id,
        result_status=AgentResultStatus.COMPLETED,
        worker_id=worker_id,
        started_at=started_at,
        finished_at=_now_iso(),
        result_payload=decision_payload.model_copy(
            update={
                "data": {
                    "insights": verification["insights"],
                    **(decision_payload.data or {}),
                }
            }
        ),
    )


async def _structured_decide(model_cls, prompt: str):
    llm = get_supervisor_llm().with_structured_output(model_cls)
    return await llm.ainvoke(prompt)


def build_failed_result(
    message: AgentWorkMessage,
    worker_id: str,
    started_at: str,
    exc: BaseException,
):
    error_payload = AgentResultErrorPayload(message=str(exc), retryable=is_retryable_error(exc))
    common_kwargs = {
        "incident_id": message.incident_id,
        "step_id": message.step_id,
        "status": message.status,
        "attempt": message.attempt,
        "dispatch_id": message.dispatch_id,
        "result_status": AgentResultStatus.FAILED,
        "worker_id": worker_id,
        "started_at": started_at,
        "finished_at": _now_iso(),
        "error_payload": error_payload,
    }
    if message.status is IncidentStatus.ANALYZING:
        return AnalyzeAgentResultMessage(**common_kwargs)
    if message.status is IncidentStatus.EXECUTING:
        return ExecuteAgentResultMessage(**common_kwargs)
    return VerifyAgentResultMessage(**common_kwargs)
