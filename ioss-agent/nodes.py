"""
Node definitions for the LangGraph workflow.
Handles flexible alert context and lets agents interpret the data.
Includes detailed logging for debugging agent flow.
"""

import json
from typing import Literal, Optional

from agents import get_supervisor_llm, get_supervisor_prompt
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
from logger import log_agent_logger, metrics_agent_logger, supervisor_logger, tool_logger
from pydantic import BaseModel, Field

from models import AnalysisContext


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

    next: Literal["LogAgent", "MetricsAgent", "KubernetesAgent", "FINISH"] = Field(
        description="The next agent to route to, or FINISH if complete"
    )
    reasoning: str = Field(description="Brief explanation for the routing decision")
    response: str = Field(
        description="When FINISH: provide RESOLUTION SUMMARY with root cause and recommendation. Otherwise: brief status update."
    )


def _heuristic_route(
    user_text: str, context: Optional[AnalysisContext] = None
) -> SupervisorDecision:
    """
    Deterministic fallback router when structured LLM output fails
    (e.g., rate limits, invalid JSON/structured output).
    """
    if context and getattr(context, "remediate", False):
        return SupervisorDecision(
            next="KubernetesAgent",
            reasoning="Fallback routing: remediation mode requires Kubernetes diagnosis and mutating tools.",
            response="Routing to KubernetesAgent for remediation in the allowed namespace.",
        )

    t = (user_text or "").lower()

    k8s_keywords = [
        "list pods",
        "pods in",
        "namespace",
        "crashloop",
        "crashloopbackoff",
        "imagepullbackoff",
        "errimagepull",
        "describe pod",
        "deployment",
        "node",
        "kubectl",
    ]
    metrics_keywords = [
        "prometheus",
        "promql",
        "cpu",
        "memory",
        "latency",
        "rate(",
        "histogram",
        "p99",
        "p95",
    ]
    logs_keywords = ["loki", "logql", "search logs", "query logs", "error logs", "stack trace"]

    if any(k in t for k in k8s_keywords) or ("pod" in t and "log" not in t and "logs" not in t):
        return SupervisorDecision(
            next="KubernetesAgent",
            reasoning="Fallback routing: request is Kubernetes status/listing or pod/deployment investigation.",
            response="Routing to KubernetesAgent to inspect pod/deployment status and events.",
        )

    # If the user explicitly wants logs from a specific pod, prefer KubernetesAgent (kubectl-style logs).
    if ("pod" in t or "container" in t) and ("log" in t or "logs" in t):
        return SupervisorDecision(
            next="KubernetesAgent",
            reasoning="Fallback routing: pod/container logs requested; KubernetesAgent can fetch pod logs directly.",
            response="Routing to KubernetesAgent to fetch pod/container logs.",
        )

    if any(k in t for k in metrics_keywords):
        return SupervisorDecision(
            next="MetricsAgent",
            reasoning="Fallback routing: metrics/Prometheus-related request.",
            response="Routing to MetricsAgent to query Prometheus metrics.",
        )

    if any(k in t for k in logs_keywords) or (
        "logs" in t and "pod" not in t and "container" not in t
    ):
        return SupervisorDecision(
            next="LogAgent",
            reasoning="Fallback routing: aggregated log search requested; use Loki/LogQL via LogAgent.",
            response="Routing to LogAgent to search logs in Loki.",
        )

    return SupervisorDecision(
        next="KubernetesAgent",
        reasoning="Fallback routing default: safest first step is Kubernetes inspection.",
        response="Routing to KubernetesAgent as the default starting point.",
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
    llm = get_supervisor_llm()
    structured_llm = llm.with_structured_output(SupervisorDecision)

    system_prompt = get_supervisor_prompt(context)
    supervisor_logger.debug(f"System prompt length: {len(system_prompt)} chars")

    messages = [
        {"role": "system", "content": system_prompt},
        *[_convert_message(m) for m in state["messages"]],
    ]

    supervisor_logger.info("Invoking LLM for routing decision...")

    try:
        decision = await structured_llm.ainvoke(messages)
        if decision is None:
            supervisor_logger.error("LLM returned None (structured output parsing may have failed)")
            raise ValueError("Supervisor decision is None")

        supervisor_logger.info(f"ROUTING DECISION: {decision.next}")
        supervisor_logger.info(f"REASONING: {decision.reasoning}")
        supervisor_logger.info(f"RESPONSE: {decision.response[:200]}...")

    except Exception as e:
        supervisor_logger.error(f"LLM invocation failed: {e}. Falling back to heuristic router.")
        last = state.get("messages", [])[-1] if state.get("messages") else None
        user_text = getattr(last, "content", str(last) if last is not None else "")
        decision = _heuristic_route(user_text, state.get("context"))
        supervisor_logger.info(f"FALLBACK ROUTING DECISION: {decision.next}")
        supervisor_logger.info(f"FALLBACK REASONING: {decision.reasoning}")
        supervisor_logger.info(f"FALLBACK RESPONSE: {decision.response[:200]}...")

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


def _convert_message(message) -> dict:
    """Convert LangChain message to dict format."""
    if hasattr(message, "content"):
        if isinstance(message, HumanMessage):
            return {"role": "user", "content": message.content}
        elif isinstance(message, AIMessage):
            return {"role": "assistant", "content": message.content}
    return {"role": "user", "content": str(message)}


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

        last_message = state["messages"][-1]
        task = last_message.content if hasattr(last_message, "content") else str(last_message)

        logger.info(f"Task received: {task[:150]}...")

        logger.info("Invoking ReAct agent...")

        result = await agent.ainvoke({"messages": [HumanMessage(content=task)]})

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

        # Extract tool results for the response
        tool_results_list = []
        for msg in final_messages:
            if isinstance(msg, ToolMessage):
                tool_results_list.append(msg.content)

        # Extract final response
        response_content = "No response generated"
        for msg in reversed(final_messages):
            if isinstance(msg, AIMessage) and msg.content:
                if not msg.tool_calls:
                    response_content = stringify_ai_content(msg.content)
                    break

        logger.info(f"Final response: {response_content[:200]}...")
        logger.info(f"Tool results collected: {len(tool_results_list)}")
        logger.info("-" * 50)

        result_type = (
            "log"
            if agent_name == "LogAgent"
            else "kubernetes"
            if agent_name == "KubernetesAgent"
            else "metric"
        )

        return {
            "messages": [AIMessage(content=f"[{agent_name}] {response_content}", name=agent_name)],
            "tool_results": {result_type: tool_results_list},
        }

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

        logger.info(f"Task: {task[:150]}...")
        logger.info("Invoking ReAct agent...")

        result = await agent.ainvoke({"messages": [HumanMessage(content=task)]})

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

        # Extract tool results for the response
        tool_results_list = []
        for msg in final_messages:
            if isinstance(msg, ToolMessage):
                tool_results_list.append(msg.content)

        # Extract final response
        response_content = "No response generated"
        for msg in reversed(final_messages):
            if isinstance(msg, AIMessage) and msg.content:
                if not msg.tool_calls:
                    response_content = stringify_ai_content(msg.content)
                    break

        logger.info(f"FINAL RESPONSE: {response_content[:300]}...")
        logger.info(f"Tool results collected: {len(tool_results_list)}")
        logger.info("-" * 50)

        result_type = (
            "log"
            if agent_name == "LogAgent"
            else "kubernetes"
            if agent_name == "KubernetesAgent"
            else "metric"
        )

        return {
            "messages": [AIMessage(content=f"[{agent_name}] {response_content}", name=agent_name)],
            "tool_results": {result_type: tool_results_list},
        }

    return agent_node
