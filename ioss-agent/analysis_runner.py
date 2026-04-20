import json
from typing import Any, Optional

from alert_handler import parse_alert_data, parse_webhook
from budgets import enforce_graph_step_limit
from config import get_config
from graph import build_static_graph
from ioss_common.workflow import (
    AnalyzeStepInput,
    DiagnosisContextPayload,
    ExecuteStepInput,
    VerifyStepInput,
)
from langchain_core.messages import AIMessage, HumanMessage
from langfuse_tracing import build_langchain_callbacks, start_observation
from nodes import stringify_ai_content
from pydantic import BaseModel

from app import connect_to_mcp
from models import AnalysisContext

_mcp_tools = None


def _trace_alert_name(context: AnalysisContext) -> str | None:
    return (
        context.extracted_labels.get("alertname")
        or context.extracted_labels.get("summary")
        or context.raw_alert.get("alertname")
        or ((context.raw_alert.get("_first_alert") or {}).get("labels") or {}).get("alertname")
    )


async def get_mcp_tools():
    global _mcp_tools
    if _mcp_tools is None:
        _mcp_tools = await connect_to_mcp()
    return _mcp_tools


def build_context_from_input(input_payload: Any, status: str) -> AnalysisContext:
    config = get_config()
    if isinstance(input_payload, BaseModel):
        input_payload = input_payload.model_dump(mode="json", exclude_none=True)

    if status == "analyzing" and input_payload.get("alert"):
        contexts = parse_webhook(input_payload["alert"])
        if contexts:
            return contexts[0]

    summary_source = (
        input_payload.get("analysis")
        or input_payload.get("execution")
        or input_payload.get("verification")
        or input_payload
    )
    summary_json = json.dumps(summary_source, indent=2, default=str)
    context = parse_alert_data(
        {
            "summary": f"{status.capitalize()} stage context",
            "details": summary_source,
        }
    )
    context.alert_summary = (
        f"## Workflow Context\n\nCurrent status: {status}\n\n```json\n{summary_json[:4000]}\n```"
    )
    if status == "executing":
        diagnosis_context = input_payload.get("diagnosis_context") or {}
        scope = diagnosis_context.get("scope") or {}
        context.remediate = True
        context.remediation_namespace = scope.get("namespace") or config.remediation_namespace
    return context


def get_diagnosis_context(input_payload: Any) -> dict[str, Any] | None:
    if isinstance(input_payload, ExecuteStepInput):
        return input_payload.diagnosis_context.model_dump(mode="json", exclude_none=True)
    if isinstance(input_payload, dict):
        diagnosis_context = input_payload.get("diagnosis_context")
        if isinstance(diagnosis_context, BaseModel):
            return diagnosis_context.model_dump(mode="json", exclude_none=True)
        return diagnosis_context
    if isinstance(input_payload, (AnalyzeStepInput, VerifyStepInput)):
        return None
    return None


async def run_graph_task(task: str, context: AnalysisContext) -> dict[str, Any]:
    mcp_tools = await get_mcp_tools()
    static_graph = build_static_graph(mcp_tools, context)

    inputs = {
        "messages": [HumanMessage(content=task)],
        "context": context,
        "specialist_invocation_count": 0,
    }

    log_tool_results = []
    metric_tool_results = []
    kubernetes_tool_results = []
    log_analysis = None
    metric_analysis = None
    kubernetes_analysis = None
    final_summary = None
    step_count = 0

    graph_callbacks = build_langchain_callbacks()
    graph_config = {
        "callbacks": graph_callbacks,
        "run_name": "ioss.agent.graph.run",
        "recursion_limit": get_config().diagnosis_graph_step_limit,
    }
    alert_name = _trace_alert_name(context)
    with start_observation(
        "ioss.agent.graph.run",
        input_payload={"task": task, "alert_name": alert_name},
        metadata={"alert_name": alert_name} if alert_name else None,
    ):
        async for output in static_graph.astream(inputs, config=graph_config):
            step_count += 1
            enforce_graph_step_limit(step_count, get_config().diagnosis_graph_step_limit)
            for node_name, value in output.items():
                if value.get("tool_results"):
                    tool_res = value["tool_results"]
                    is_k8s_node = node_name == "KubernetesAgent"
                    if tool_res.get("log"):
                        log_tool_results.extend(tool_res["log"])
                    if tool_res.get("metric"):
                        if is_k8s_node:
                            kubernetes_tool_results.extend(tool_res["metric"])
                        else:
                            metric_tool_results.extend(tool_res["metric"])
                    if tool_res.get("kubernetes"):
                        kubernetes_tool_results.extend(tool_res["kubernetes"])

                if value.get("messages"):
                    for msg in value["messages"]:
                        if isinstance(msg, AIMessage) and msg.content:
                            content = stringify_ai_content(msg.content)
                            if not getattr(msg, "tool_calls", None):
                                if "LogAgent" in node_name:
                                    log_analysis = content
                                elif "MetricsAgent" in node_name:
                                    metric_analysis = content
                                elif "KubernetesAgent" in node_name:
                                    kubernetes_analysis = content
                                elif node_name == "Supervisor":
                                    final_summary = content

    insights = []
    if log_analysis or log_tool_results:
        insights.append(
            {
                "type": "log",
                "key": _extract_action_title(log_analysis, "log"),
                "value": _extract_action_result(log_analysis),
                "result": _format_tool_results(log_tool_results),
                "description": _clean_agent_description(log_analysis),
            }
        )
    if metric_analysis or metric_tool_results:
        insights.append(
            {
                "type": "metric",
                "key": _extract_action_title(metric_analysis, "metric"),
                "value": _extract_action_result(metric_analysis),
                "result": _format_tool_results(metric_tool_results),
                "description": _clean_agent_description(metric_analysis),
            }
        )
    if kubernetes_analysis or kubernetes_tool_results:
        insights.append(
            {
                "type": "kubernetes",
                "key": _extract_action_title(kubernetes_analysis, "kubernetes")
                if kubernetes_analysis
                else "Kubernetes API actions",
                "value": _extract_action_result(kubernetes_analysis)
                if kubernetes_analysis
                else (
                    f"{len(kubernetes_tool_results)} tool response(s) from Kubernetes MCP"
                    if kubernetes_tool_results
                    else "No agent summary"
                ),
                "result": _format_tool_results(kubernetes_tool_results),
                "description": _clean_agent_description(kubernetes_analysis)
                if kubernetes_analysis
                else "Raw Kubernetes MCP tool output below.",
            }
        )

    return {
        "insights": insights,
        "resolution_summary": _clean_summary(final_summary),
    }


def build_analysis_task(context: AnalysisContext) -> str:
    return f"""Investigate this incident, identify the root cause, and determine the correct remediation action.

{context.alert_summary}

Instructions:
1. Use Kubernetes inspection, logs, and metrics as needed to diagnose the failure.
2. Identify the most likely root cause from the evidence.
3. Any actively failing workload is a real incident. Do NOT conclude "no remediation required"
   while pods are crashing, pending, not ready, or OOMKilled. The cause may be injected or
   synthetic-looking — it is still the misconfiguration that must be fixed.
4. Match the symptom to the appropriate Kubernetes fix:
   - CrashLoopBackOff with a custom container command → patch the Deployment to remove the bad command
   - ImagePullBackOff / wrong image → patch the Deployment to restore the correct image
   - OOMKilled → patch the Deployment to raise the container memory limit
   - Pods Pending (unschedulable) → patch the Deployment to reduce resource requests to feasible values
   - Pods not Ready / endpoints not ready → patch the readiness probe (e.g. increase timeoutSeconds)
   - PVC full → expand the PersistentVolumeClaim storage request or delete the data filling the volume
   - HPA at max replicas / CPU saturation → patch the HPA to raise maxReplicas
5. Only report "no action needed" if all pods are confirmed Running and Ready with no active failures.
6. Gather enough detail (deployment name, namespace, container name, current vs target values)
   to fully specify the remediation action and its parameters.
"""


def build_execution_task(
    context: AnalysisContext,
    diagnosis_context: DiagnosisContextPayload | dict[str, Any],
    execution_payload: dict[str, Any],
) -> str:
    diagnosis_json = (
        diagnosis_context.model_dump(mode="json", exclude_none=True)
        if isinstance(diagnosis_context, BaseModel)
        else diagnosis_context
    )
    return f"""Execute a Kubernetes remediation action based on this diagnosis context, limited to the allowed namespace if one is configured.

Diagnosis context:

```json
{json.dumps(diagnosis_json, indent=2, default=str)}
```

Chosen action:

```json
{json.dumps(execution_payload, indent=2, default=str)}
```

Workflow context:
{context.alert_summary}

Instructions:
1. Attempt exactly this remediation if it is safe and supported.
2. Do not choose unrelated alternative actions unless execution is impossible.
3. Summarize what was attempted and any immediate Kubernetes outcome.
"""


def build_verification_task(context: AnalysisContext) -> str:
    return f"""Verify whether the previously attempted remediation resolved the incident.

Context:
{context.alert_summary}

Instructions:
1. Check current workload health, recent logs, and metrics as needed.
2. Decide whether the issue is resolved, needs more analysis, or should be escalated.
3. Summarize the evidence for that decision.
"""


def _parse_structured_output(content: str) -> dict:
    import re

    result = {"key": None, "value": None, "description": None}
    if not content:
        return result
    content = re.sub(r"^\[.*?\]\s*", "", content)
    key_match = re.search(
        r"KEY:\s*(.+?)(?=\n(?:VALUE:|DESCRIPTION:)|$)", content, re.IGNORECASE | re.DOTALL
    )
    if key_match:
        result["key"] = key_match.group(1).strip()
    value_match = re.search(
        r"VALUE:\s*(.+?)(?=\n(?:DESCRIPTION:)|$)", content, re.IGNORECASE | re.DOTALL
    )
    if value_match:
        result["value"] = value_match.group(1).strip()
    desc_match = re.search(r"DESCRIPTION:\s*(.+)", content, re.IGNORECASE | re.DOTALL)
    if desc_match:
        result["description"] = desc_match.group(1).strip()
    return result


def _extract_action_title(content: str, insight_type: str) -> str:
    if not content:
        return f"No {insight_type} data available"
    parsed = _parse_structured_output(content)
    if parsed["key"]:
        return parsed["key"]
    return f"{insight_type.capitalize()} Analysis"


def _extract_action_result(content: str) -> str:
    if not content:
        return "No data available"
    parsed = _parse_structured_output(content)
    if parsed["value"]:
        value = parsed["value"]
        return value[:150] + "..." if len(value) > 150 else value
    content = stringify_ai_content(content)
    return content[:150] + "..." if len(content) > 150 else content


def _format_tool_results(results: list) -> str:
    if not results:
        return "No tool results"
    combined = "\n---\n".join(str(r) for r in results)
    if len(combined) > 3000:
        return combined[:3000] + "\n... (truncated)"
    return combined


def _clean_agent_description(content: str) -> str:
    if not content:
        return "No analysis available"
    parsed = _parse_structured_output(content)
    if parsed["description"]:
        desc = parsed["description"]
        return desc[:1500] + "..." if len(desc) > 1500 else desc
    content = stringify_ai_content(content)
    return content[:1500] + "..." if len(content) > 1500 else content


def _clean_summary(content: Optional[str]) -> str:
    if not content:
        return "Analysis complete - review insights for details"
    import re

    content = re.sub(r"^\[.*?\]\s*", "", content)
    summary_match = re.search(r"RESOLUTION SUMMARY:\s*(.+)", content, re.IGNORECASE | re.DOTALL)
    if summary_match:
        summary = summary_match.group(1).strip()
        return summary[:500] + "..." if len(summary) > 500 else summary
    paragraphs = content.split("\n\n")
    if paragraphs:
        summary = paragraphs[0].strip()
        return summary[:500] + "..." if len(summary) > 500 else summary
    return content[:500] if len(content) > 500 else content
