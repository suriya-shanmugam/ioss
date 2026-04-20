"""
Node definitions for the LangGraph workflow.
Handles flexible alert context and lets agents interpret the data.
Includes detailed logging for debugging agent flow.
"""

import json
import re
from typing import Any, Literal

from agent_prompts import get_supervisor_prompt
from agents import get_role_config
from budgets import (
    enforce_specialist_invocation_limit,
    tool_turn_budget,
)
from config import get_config
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
from logger import log_agent_logger, metrics_agent_logger, supervisor_logger, tool_logger
from pydantic import BaseModel, ConfigDict, Field, ValidationError
from structured_output import invoke_structured

from models import (
    ToolUseRecord,
    WorkerMemory,
    WorkerReport,
    WorkerReportEnvelope,
)


def stringify_ai_content(content) -> str:
    """Normalize Gemini / multimodal AIMessage.content (str or list of blocks) to plain text."""
    if content is None:
        return ""
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts: list[str] = []
        for item in content:
            if isinstance(item, dict) and item.get("type") == "text":
                parts.append(str(item.get("text") or ""))
            elif isinstance(item, str):
                parts.append(item)
            else:
                parts.append(str(item))
        return "\n".join(parts) if parts else ""
    return str(content)


class SupervisorDecision(BaseModel):
    """Schema for supervisor routing decisions."""

    model_config = ConfigDict(extra="forbid")

    next: Literal["LogAgent", "MetricsAgent", "KubernetesAgent", "FINISH"] = Field(
        description="The next agent to route to, or FINISH if complete"
    )
    reasoning: str = Field(description="Brief explanation for the routing decision")
    response: str = Field(
        description="When FINISH: provide RESOLUTION SUMMARY with root cause and recommendation. Otherwise: brief status update."
    )


ROLE_BY_AGENT_NAME = {
    "LogAgent": "logs_agent",
    "MetricsAgent": "metrics_agent",
    "KubernetesAgent": "kubernetes_agent",
}


WORKER_AGENT_NAMES = frozenset({"LogAgent", "MetricsAgent", "KubernetesAgent"})
MAX_TOOL_ARG_KEYS = 8
MAX_TOOL_ARG_ITEMS = 8
MAX_TOOL_ARG_TEXT = 200


def _result_type_for_agent(agent_name: str) -> str:
    return (
        "log"
        if agent_name == "LogAgent"
        else "kubernetes"
        if agent_name == "KubernetesAgent"
        else "metric"
    )


def _default_worker_report(agent_name: str, response_content: str) -> WorkerReport:
    trimmed = response_content.strip()
    summary = (
        trimmed[:500]
        if trimmed
        else f"{agent_name} returned no final response. Review shaped tool results for details."
    )
    return WorkerReport(summary=summary, evidence=[], confidence="low", status="inconclusive")


def _strip_markdown_fences(text: str) -> str:
    """Strip leading/trailing markdown code fences that LLMs occasionally add."""
    stripped = text.strip()
    stripped = re.sub(r"^```(?:json)?\s*", "", stripped)
    stripped = re.sub(r"\s*```$", "", stripped)
    return stripped.strip()


def _parse_worker_report(agent_name: str, response_content: str) -> WorkerReportEnvelope:
    cleaned = _strip_markdown_fences(response_content)
    try:
        return WorkerReportEnvelope(
            valid=True, report=WorkerReport.model_validate_json(response_content)
        )
    except ValidationError as exc:
        tool_logger.warning("Invalid structured worker output agent=%s error=%s", agent_name, exc)
        return WorkerReportEnvelope(
            valid=False, report=_default_worker_report(agent_name, response_content)
        )
    except json.JSONDecodeError as exc:
        tool_logger.warning("Non-JSON structured worker output agent=%s error=%s", agent_name, exc)
        return WorkerReportEnvelope(
            valid=False, report=_default_worker_report(agent_name, response_content)
        )


def _compact_value(value: Any) -> Any:
    if isinstance(value, str):
        return value[:MAX_TOOL_ARG_TEXT]
    if isinstance(value, list):
        return [_compact_value(item) for item in value[:MAX_TOOL_ARG_ITEMS]]
    if isinstance(value, dict):
        keys = list(value.keys())[:MAX_TOOL_ARG_KEYS]
        return {str(key): _compact_value(value[key]) for key in keys}
    return value


def _collect_tool_use_records(final_messages: list) -> list[ToolUseRecord]:
    records: list[ToolUseRecord] = []
    for msg in final_messages:
        if not isinstance(msg, AIMessage) or not msg.tool_calls:
            continue
        for tool_call in msg.tool_calls:
            tool_name = str(tool_call.get("name") or "unknown")
            args = tool_call.get("args") or {}
            normalized_args = (
                _compact_value(args) if isinstance(args, dict) else {"value": str(args)}
            )
            records.append(ToolUseRecord(tool_name=tool_name, args=normalized_args))
    return records


def _build_worker_memory(
    *, worker_report: WorkerReport, final_messages: list, prior_memory: WorkerMemory | None = None
) -> WorkerMemory:
    return WorkerMemory(
        summary=worker_report.summary,
        confidence=worker_report.confidence,
        evidence=worker_report.evidence or (prior_memory.evidence if prior_memory else []),
        tools_used=_collect_tool_use_records(final_messages),
    )


def _format_worker_memory_for_prompt(memory: WorkerMemory | dict | None) -> str:
    if not memory:
        return ""
    worker_memory = (
        memory if isinstance(memory, WorkerMemory) else WorkerMemory.model_validate(memory)
    )
    payload = worker_memory.model_dump(mode="json")
    instructions = (
        "PRIOR_WORKER_MEMORY_JSON is carry-forward state from this same worker's earlier turns.\n"
        "Use it to avoid repeating the same investigation steps and to build on prior evidence."
    )
    return f"{instructions}\n\nPRIOR_WORKER_MEMORY_JSON:\n{json.dumps(payload, ensure_ascii=True)}"


def _build_worker_input(task: str, memory: WorkerMemory | dict | None) -> str:
    memory_block = _format_worker_memory_for_prompt(memory)
    if not memory_block:
        return task
    return f"{task}\n\n{memory_block}"


def _normalize_worker_report_envelope(report: Any) -> WorkerReportEnvelope | None:
    if not report:
        return None
    if isinstance(report, WorkerReportEnvelope):
        return report
    try:
        return WorkerReportEnvelope.model_validate(report)
    except ValidationError:
        return None


def _worker_status_map(worker_reports: dict) -> dict[str, str | None]:
    statuses: dict[str, str | None] = {}
    for report_type in ("log", "metric", "kubernetes"):
        envelope = _normalize_worker_report_envelope(worker_reports.get(report_type))
        if envelope is None:
            statuses[report_type] = None
            continue
        report = envelope.report
        statuses[report_type] = report.status if envelope.valid and report else "inconclusive"
    return statuses


def _format_worker_status_guidance(worker_reports: dict) -> str:
    statuses = _worker_status_map(worker_reports)
    rendered = ", ".join(
        f"{report_type}={status or 'missing'}" for report_type, status in statuses.items()
    )
    guidance = [
        f"Worker status summary: {rendered}.",
        "Use worker status to decide whether investigation is complete.",
        "Prefer escalation when available worker reports remain inconclusive and no conclusive result exists.",
        "Treat blocked reports as unavailable evidence, not as conclusive findings.",
        "Prefer FINISH when the available evidence is conclusive enough to answer the user's request.",
    ]
    return "\n".join(guidance)


def _override_premature_finish(
    decision: SupervisorDecision, worker_reports: dict
) -> SupervisorDecision:
    if decision.next != "FINISH" or not worker_reports:
        return decision

    statuses = _worker_status_map(worker_reports)
    available_statuses = [status for status in statuses.values() if status is not None]
    if not available_statuses:
        return decision

    if any(status == "conclusive" for status in available_statuses):
        return decision

    if any(status in {"inconclusive", "blocked"} for status in available_statuses):
        unresolved_domains = [
            report_type
            for report_type, status in statuses.items()
            if status in {"inconclusive", "blocked"}
        ]
        return SupervisorDecision(
            next="FINISH",
            reasoning=(
                "No worker produced a conclusive result. Escalating to a human operator instead "
                f"of continuing automation. Unresolved domains: {', '.join(unresolved_domains)}."
            ),
            response=(
                "RESOLUTION SUMMARY:\n"
                "Automation did not reach a conclusive diagnosis from the available worker "
                "investigation results. Escalate this incident to a human operator for manual "
                f"follow-up on the unresolved domains: {', '.join(unresolved_domains)}."
            ),
        )

    return decision


def _finalize_agent_result(
    *,
    agent_name: str,
    final_messages: list,
    prior_memory: WorkerMemory | dict | None,
    logger,
) -> dict:
    tool_results_list = []
    for msg in final_messages:
        if isinstance(msg, ToolMessage):
            tool_results_list.append(msg.content)

    response_content = ""
    for msg in reversed(final_messages):
        if isinstance(msg, AIMessage) and msg.content and not msg.tool_calls:
            response_content = stringify_ai_content(msg.content)
            break

    worker_report_envelope = _parse_worker_report(agent_name, response_content)
    worker_report = worker_report_envelope.report or _default_worker_report(
        agent_name, response_content
    )
    worker_memory = _build_worker_memory(
        worker_report=worker_report,
        final_messages=final_messages,
        prior_memory=(
            prior_memory
            if isinstance(prior_memory, WorkerMemory) or prior_memory is None
            else WorkerMemory.model_validate(prior_memory)
        ),
    )

    logger.info(f"Final response: {response_content[:200]}...")
    logger.info(f"Tool results collected: {len(tool_results_list)}")
    logger.info("Structured worker summary: %s", worker_report.summary[:200])
    result_type = _result_type_for_agent(agent_name)
    report_payload = worker_report_envelope.model_dump(mode="json")
    memory_payload = worker_memory.model_dump(mode="json")
    logger.info("Structured worker report: %s", json.dumps(report_payload))
    logger.info("Worker memory updated: %s", json.dumps(memory_payload))
    logger.info("-" * 50)
    return {
        "messages": [AIMessage(content=f"[{agent_name}] {worker_report.summary}", name=agent_name)],
        "specialist_invocation_count": 1,
        "tool_results": {result_type: tool_results_list},
        "worker_reports": {result_type: report_payload},
        "worker_memory": {result_type: memory_payload},
    }


def _agent_recursion_config(agent_name: str) -> dict[str, int]:
    role = ROLE_BY_AGENT_NAME[agent_name]
    role_config = get_role_config(role)
    return {"recursion_limit": role_config.recursion_limit}


def _enforce_specialist_budget(state: dict) -> None:
    config = get_config()
    current_count = int(state.get("specialist_invocation_count") or 0)
    enforce_specialist_invocation_limit(
        current_count,
        config.diagnosis_specialist_invocation_limit,
    )


async def supervisor_node(state: dict) -> dict:
    """
    Supervisor node that routes to specialized agents.
    """
    supervisor_logger.info("=" * 50)
    supervisor_logger.info("SUPERVISOR NODE INVOKED")
    supervisor_logger.info("=" * 50)

    # Log current state
    message_count = len(state.get("messages", []))
    supervisor_logger.info(f"Current message count: {message_count}")

    # Log last few messages for context
    for i, msg in enumerate(state.get("messages", [])[-3:]):
        msg_type = type(msg).__name__
        content_preview = str(msg.content)[:100] if hasattr(msg, "content") else str(msg)[:100]
        supervisor_logger.debug(f"  Message[-{3 - i}] ({msg_type}): {content_preview}...")

    context = state.get("context")
    if context:
        supervisor_logger.info(f"Alert context present: {len(context.extracted_labels)} labels")
        supervisor_logger.debug(f"  Labels: {context.extracted_labels}")

    supervisor_logger.info("Creating supervisor LLM for routing decision")

    system_prompt = get_supervisor_prompt(context)
    supervisor_logger.debug(f"System prompt length: {len(system_prompt)} chars")

    worker_reports = state.get("worker_reports") or {}
    if worker_reports:
        supervisor_logger.info(
            "Structured worker reports available: %s", ",".join(sorted(worker_reports.keys()))
        )

    messages = [{"role": "system", "content": system_prompt}]
    if worker_reports:
        messages.append(
            {
                "role": "system",
                "content": _format_worker_reports_for_supervisor(worker_reports),
            }
        )
        messages.append(
            {
                "role": "system",
                "content": _format_worker_status_guidance(worker_reports),
            }
        )
    messages.extend(
        converted
        for m in state["messages"]
        if (converted := _convert_message_for_supervisor(m)) is not None
    )

    supervisor_logger.info("Invoking LLM for routing decision...")

    try:
        decision = await invoke_structured(
            "supervisor",
            SupervisorDecision,
            messages,
            logger=supervisor_logger,
        )
        if decision is None:
            supervisor_logger.error("LLM returned None (structured output parsing may have failed)")
            raise ValueError("Supervisor decision is None")

        decision = _override_premature_finish(decision, worker_reports)
        supervisor_logger.info(f"ROUTING DECISION: {decision.next}")
        supervisor_logger.info(f"REASONING: {decision.reasoning}")
        supervisor_logger.info(f"RESPONSE: {decision.response[:200]}...")

    except Exception as e:
        supervisor_logger.exception("LLM invocation failed during supervisor routing")
        decision = SupervisorDecision(
            next="FINISH",
            reasoning=f"Supervisor structured routing failed: {type(e).__name__}",
            response=(
                "Supervisor routing failed before selecting a specialist agent. "
                f"Error: {type(e).__name__}: {e}"
            ),
        )

    supervisor_logger.info("-" * 50)

    return {
        "next": decision.next,
        "messages": [
            AIMessage(
                content=f"[Supervisor] {decision.response}",
                additional_kwargs={"reasoning": decision.reasoning},
            )
        ],
    }


def _convert_message_for_supervisor(message) -> dict | None:
    """Convert non-worker messages for supervisor context.

    Worker summary messages are skipped because structured worker reports are
    injected separately into the supervisor prompt context.
    """
    if isinstance(message, AIMessage) and getattr(message, "name", None) in WORKER_AGENT_NAMES:
        return None
    if hasattr(message, "content"):
        if isinstance(message, HumanMessage):
            return {"role": "user", "content": message.content}
        if isinstance(message, AIMessage):
            return {"role": "assistant", "content": message.content}
    return {"role": "user", "content": str(message)}


def _format_worker_reports_for_supervisor(worker_reports: dict) -> str:
    """Serialize worker reports into a stable JSON supervisor context."""
    normalized_reports: dict[str, dict | None] = {}

    for report_type in ("log", "metric", "kubernetes"):
        report = worker_reports.get(report_type)
        if not report:
            normalized_reports[report_type] = None
            continue
        worker_report_envelope = _normalize_worker_report_envelope(report)
        if worker_report_envelope is None:
            normalized_reports[report_type] = {"valid": False, "report": None}
            continue

        normalized_reports[report_type] = worker_report_envelope.model_dump(mode="json")

    instructions = (
        "WORKER_REPORTS_JSON is a JSON object keyed by worker domain: log, metric, kubernetes.\n"
        "Each entry contains: valid and report.\n"
        "Each worker report contains: summary, confidence, status, and evidence[].\n"
        "Status meanings: conclusive, inconclusive, blocked, not_applicable.\n"
        "Each evidence item contains: source and detail.\n"
        "Use this JSON as the primary evidence from workers when routing or synthesizing findings."
    )
    payload = {"worker_reports": normalized_reports}
    return f"{instructions}\n\nWORKER_REPORTS_JSON:\n{json.dumps(payload, ensure_ascii=True)}"


def create_agent_node(agent, agent_name: str):
    """Create a node that wraps a ReAct agent with logging."""

    # Select logger based on agent name
    if "log" in agent_name.lower():
        logger = log_agent_logger
    elif "metric" in agent_name.lower():
        logger = metrics_agent_logger
    else:
        logger = tool_logger

    async def agent_node(state: dict) -> dict:
        logger.info("=" * 50)
        logger.info(f"{agent_name.upper()} NODE INVOKED")
        logger.info("=" * 50)
        _enforce_specialist_budget(state)

        last_message = state["messages"][-1]
        task = last_message.content if hasattr(last_message, "content") else str(last_message)
        result_type = _result_type_for_agent(agent_name)
        prior_memory = (state.get("worker_memory") or {}).get(result_type)
        worker_input = _build_worker_input(task, prior_memory)

        logger.info(f"Task received: {task[:150]}...")
        if prior_memory:
            logger.info("Carry-forward worker memory available for %s", result_type)

        logger.info("Invoking ReAct agent...")
        recursion_config = _agent_recursion_config(agent_name)
        turn_tool_call_limit = get_config().diagnosis_turn_tool_call_limit

        with tool_turn_budget(turn_tool_call_limit):
            result = await agent.ainvoke(
                {"messages": [HumanMessage(content=worker_input)]},
                config=recursion_config,
            )

        # Log all messages from agent execution
        final_messages = result.get("messages", [])
        logger.info(f"Agent returned {len(final_messages)} messages")

        for i, msg in enumerate(final_messages):
            msg_type = type(msg).__name__

            if isinstance(msg, ToolMessage):
                tool_logger.info(f"  [{i}] TOOL RESPONSE:")
                tool_logger.info(f"       Tool Call ID: {msg.tool_call_id}")
                content_str = str(msg.content)
                tool_logger.info(f"       Content length: {len(content_str)} chars")
                tool_logger.debug(f"       Content preview: {content_str[:500]}...")

            elif isinstance(msg, AIMessage):
                if msg.tool_calls:
                    for tc in msg.tool_calls:
                        tool_logger.info(f"  [{i}] TOOL CALL:")
                        tool_logger.info(f"       Tool: {tc.get('name', 'unknown')}")
                        tool_logger.info(
                            f"       Args: {json.dumps(tc.get('args', {}), indent=2)[:300]}"
                        )
                else:
                    logger.info(f"  [{i}] AI RESPONSE:")
                    logger.info(f"       Content: {stringify_ai_content(msg.content)[:200]}...")
            else:
                logger.debug(f"  [{i}] {msg_type}: {str(msg)[:100]}...")

        return _finalize_agent_result(
            agent_name=agent_name,
            final_messages=final_messages,
            prior_memory=prior_memory,
            logger=logger,
        )

    return agent_node


def create_context_aware_agent_node(agent_factory, agent_name: str, tools: list):
    """
    Create agent node that rebuilds agent with fresh context.
    Includes detailed logging of the process.
    """

    # Select logger based on agent name
    if "log" in agent_name.lower():
        logger = log_agent_logger
    elif "metric" in agent_name.lower():
        logger = metrics_agent_logger
    else:
        logger = tool_logger

    async def agent_node(state: dict) -> dict:
        logger.info("=" * 50)
        logger.info(f"{agent_name.upper()} NODE INVOKED (Context-Aware)")
        logger.info("=" * 50)
        _enforce_specialist_budget(state)

        context = state.get("context")

        if context:
            logger.info("Building agent with alert context:")
            logger.info(f"  Labels: {context.extracted_labels}")
            if agent_name == "LogAgent":
                logger.info(f"  Suggested LogQL: {context.suggested_logql}")
            elif agent_name == "MetricsAgent" and context.suggested_promql:
                logger.info(f"  Suggested PromQL: {context.suggested_promql[:2]}...")
        else:
            logger.info("No context - using default agent configuration")

        # Create agent with context
        logger.debug("Creating agent instance...")
        agent = agent_factory(tools, context)

        last_message = state["messages"][-1]
        task = last_message.content if hasattr(last_message, "content") else str(last_message)
        result_type = _result_type_for_agent(agent_name)
        prior_memory = (state.get("worker_memory") or {}).get(result_type)
        worker_input = _build_worker_input(task, prior_memory)

        logger.info(f"Task: {task[:150]}...")
        if prior_memory:
            logger.info("Carry-forward worker memory available for %s", result_type)
        logger.info("Invoking ReAct agent...")
        recursion_config = _agent_recursion_config(agent_name)
        turn_tool_call_limit = get_config().diagnosis_turn_tool_call_limit

        with tool_turn_budget(turn_tool_call_limit):
            result = await agent.ainvoke(
                {"messages": [HumanMessage(content=worker_input)]},
                config=recursion_config,
            )

        # Log all messages from agent execution
        final_messages = result.get("messages", [])
        logger.info(f"Agent returned {len(final_messages)} messages")

        tool_call_count = 0
        tool_response_count = 0

        for i, msg in enumerate(final_messages):
            if isinstance(msg, ToolMessage):
                tool_response_count += 1
                tool_logger.info(f"  [{i}] TOOL RESPONSE #{tool_response_count}:")
                tool_logger.info(f"       Tool Call ID: {msg.tool_call_id}")
                content_str = str(msg.content)
                tool_logger.info(f"       Content length: {len(content_str)} chars")
                # Try to parse and pretty print if JSON
                try:
                    parsed = json.loads(content_str)
                    tool_logger.debug(
                        f"       Parsed response: {json.dumps(parsed, indent=2)[:500]}..."
                    )
                except Exception:
                    tool_logger.debug(f"       Raw content: {content_str[:500]}...")

            elif isinstance(msg, AIMessage):
                if msg.tool_calls:
                    for tc in msg.tool_calls:
                        tool_call_count += 1
                        tool_logger.info(f"  [{i}] TOOL CALL #{tool_call_count}:")
                        tool_logger.info(f"       Tool: {tc.get('name', 'unknown')}")
                        args = tc.get("args", {})
                        tool_logger.info("       Arguments:")
                        for k, v in args.items():
                            v_str = str(v)
                            tool_logger.info(
                                f"         {k}: {v_str[:100]}{'...' if len(v_str) > 100 else ''}"
                            )
                else:
                    if msg.content:
                        logger.info(f"  [{i}] AI RESPONSE:")
                        logger.info(f"       {stringify_ai_content(msg.content)[:300]}...")

        logger.info(f"Summary: {tool_call_count} tool calls, {tool_response_count} tool responses")

        return _finalize_agent_result(
            agent_name=agent_name,
            final_messages=final_messages,
            prior_memory=prior_memory,
            logger=logger,
        )

    return agent_node
