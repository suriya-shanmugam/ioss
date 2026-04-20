"""
FastAPI REST API for the IOSS Backend Agent.
Accepts flexible alert formats and lets agents interpret the data.
Includes comprehensive logging for debugging.
"""

import json
from contextlib import asynccontextmanager
from datetime import datetime
from typing import Any, Dict, List, Optional

from alert_handler import parse_alert_data, parse_webhook
from budgets import DiagnosisBudgetExceededError, enforce_graph_step_limit
from config import get_config
from fastapi import BackgroundTasks, FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from graph import build_graph, build_static_graph, get_graph_visualization
from langchain_core.messages import AIMessage, HumanMessage
from logger import api_logger, setup_logging
from nodes import stringify_ai_content
from pydantic import BaseModel
from tracing import setup_tracing

from models import AnalysisContext, WorkerReport, WorkerReportEnvelope

# --- Global State ---
mcp_tools = None
graph = None


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Application lifespan manager."""
    global mcp_tools, graph

    setup_logging("INFO")

    config = get_config()
    api_logger.info("=" * 50)
    api_logger.info("IOSS BACKEND AGENT API STARTING")
    api_logger.info("=" * 50)
    if config.grafana.mcp_url:
        api_logger.info(f"Grafana MCP URL: {config.grafana.mcp_url}")
    if config.kubernetes.mcp_url:
        api_logger.info(f"Kubernetes MCP URL: {config.kubernetes.mcp_url}")

    from app import connect_to_mcp

    try:
        api_logger.info("Connecting to MCP server(s)...")
        mcp_tools = await connect_to_mcp()
        api_logger.info(f"Connected! Found {len(mcp_tools)} tools:")
        for tool in mcp_tools:
            api_logger.info(f"  - {tool.name}")
        api_logger.info("Building agent workflow graph...")
        graph = build_graph(mcp_tools)
        api_logger.info("Graph ready!")
    except ConnectionError as e:
        api_logger.error(f"Startup failed: {e}")
        raise
    except Exception as e:
        api_logger.error(f"Startup failed: {e}")
        raise

    api_logger.info("API server ready to accept requests")
    api_logger.info("-" * 50)

    yield

    api_logger.info("Shutting down...")


# --- FastAPI App ---
app = FastAPI(
    title="IOSS Backend Agent API",
    description="Intelligent Observability Stack System - Flexible Alert Analysis",
    version="1.0.0",
    lifespan=lifespan,
)
setup_tracing(app)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


# --- Flexible Request Models ---
class AnalyzeRequest(BaseModel):
    """Request for manual analysis - accepts any format."""

    query: Optional[str] = None
    data: Optional[Dict[str, Any]] = None
    remediate: bool = False
    remediation_namespace: Optional[str] = None

    class Config:
        extra = "allow"


# Store for background analysis results
analysis_results: dict = {}


def _graph_stream_config() -> dict[str, int]:
    return {"recursion_limit": get_config().diagnosis_graph_step_limit}


def _budget_error_result(exc: DiagnosisBudgetExceededError) -> dict:
    budget_label = exc.budget_name.replace("-", " ")
    return {
        "insights": [
            {
                "type": "error",
                "key": f"{budget_label.capitalize()} budget exceeded",
                "value": f"Stopped after exceeding the {budget_label} budget",
                "result": str(exc),
                "description": (
                    f"The diagnosis run exceeded the configured {budget_label} cap. "
                    f"Limit={exc.limit}, observed={exc.observed}."
                ),
            }
        ],
        "resolution_summary": (
            f"Agent diagnosis stopped because the {budget_label} budget was exceeded "
            f"(limit={exc.limit}, observed={exc.observed})."
        ),
    }


def _merge_remediation_context(
    context: Optional[AnalysisContext],
    remediate: bool,
    remediation_namespace: Optional[str],
    query: Optional[str],
) -> Optional[AnalysisContext]:
    cfg = get_config()
    if context is None:
        if not remediate:
            return None
        return AnalysisContext(
            alert_summary=query or "Remediation-enabled session.",
            remediate=True,
            remediation_namespace=remediation_namespace or cfg.remediation_namespace,
        )
    if remediate:
        context.remediate = True
    if remediation_namespace:
        context.remediation_namespace = remediation_namespace
    if context.remediate and not context.remediation_namespace:
        context.remediation_namespace = (
            context.extracted_labels.get("k8s_namespace_name")
            or context.extracted_labels.get("namespace")
            or cfg.remediation_namespace
        )
    return context


def _apply_webhook_remediation_flags(contexts: List[AnalysisContext], body: Dict[str, Any]) -> None:
    if not body.get("remediate"):
        return
    cfg = get_config()
    for ctx in contexts:
        ctx.remediate = True
        ns = body.get("remediation_namespace")
        if ns:
            ctx.remediation_namespace = ns
        elif not ctx.remediation_namespace:
            ctx.remediation_namespace = (
                ctx.extracted_labels.get("k8s_namespace_name")
                or ctx.extracted_labels.get("namespace")
                or cfg.remediation_namespace
            )


# --- Endpoints ---
@app.get("/")
async def root():
    """Health check endpoint."""
    api_logger.debug("Health check requested")
    return {
        "status": "healthy",
        "service": "IOSS Backend Agent",
        "version": "1.0.0",
    }


@app.get("/health")
async def health_check():
    """Detailed health check."""
    api_logger.info("Detailed health check requested")
    config = get_config()
    return {
        "status": "healthy",
        "mcp_connected": mcp_tools is not None,
        "tools_available": [t.name for t in mcp_tools] if mcp_tools else [],
        "config": {
            "grafana_mcp_url": config.grafana.mcp_url,
            "kubernetes_mcp_url": config.kubernetes.mcp_url,
            "loki_datasource": config.grafana.loki_datasource_uid,
            "prometheus_datasource": config.grafana.prometheus_datasource_uid,
            "diagnosis_graph_step_limit": config.diagnosis_graph_step_limit,
            "diagnosis_specialist_invocation_limit": config.diagnosis_specialist_invocation_limit,
            "diagnosis_turn_tool_call_limit": config.diagnosis_turn_tool_call_limit,
        },
    }


@app.get("/graph")
async def get_graph():
    """Get the workflow graph visualization."""
    return {"visualization": get_graph_visualization()}


@app.post("/analyze")
async def analyze(request: AnalyzeRequest):
    """
    Run analysis with a query or alert data.
    Accepts flexible input - agent will interpret.
    """
    api_logger.info("=" * 50)
    api_logger.info("ANALYZE REQUEST RECEIVED")
    api_logger.info("=" * 50)

    if not graph:
        api_logger.error("Agent not initialized")
        raise HTTPException(status_code=503, detail="Agent not initialized")

    start_time = datetime.utcnow()
    context = None

    # If data provided, parse it into context
    if request.data:
        api_logger.info(f"Alert data provided: {json.dumps(request.data, default=str)[:200]}...")
        context = parse_alert_data(request.data)
        api_logger.info(f"Context created: {context.extracted_labels}")
        query = (
            request.query
            or f"Analyze this alert and find the root cause:\n\n{context.alert_summary}"
        )
    else:
        query = request.query or "Check for any recent errors in the system"

    context = _merge_remediation_context(
        context,
        request.remediate,
        request.remediation_namespace,
        request.query,
    )
    if request.remediate:
        api_logger.info(
            f"Remediation path: remediate=True namespace={context.remediation_namespace if context else None}"
        )

    api_logger.info(f"Query: {query[:100]}...")

    # Run analysis
    inputs = {
        "messages": [HumanMessage(content=query)],
        "context": context,
        "specialist_invocation_count": 0,
    }

    analysis_parts = []
    step_count = 0

    try:
        api_logger.info("Starting graph execution...")
        async for output in graph.astream(inputs, config=_graph_stream_config()):
            step_count += 1
            enforce_graph_step_limit(step_count, get_config().diagnosis_graph_step_limit)
            api_logger.info(f"Step {step_count}: {list(output.keys())}")

            for node_name, value in output.items():
                if value.get("messages"):
                    msg = value["messages"][-1]
                    if hasattr(msg, "content"):
                        api_logger.info(f"  {node_name}: {msg.content[:100]}...")
                        analysis_parts.append({"agent": node_name, "content": msg.content})

    except DiagnosisBudgetExceededError as e:
        api_logger.error(f"Analysis stopped on budget limit: {e}")
        raise HTTPException(status_code=422, detail=str(e))
    except Exception as e:
        api_logger.error(f"Analysis failed: {e}")
        raise HTTPException(status_code=500, detail=f"Analysis failed: {str(e)}")

    execution_time = (datetime.utcnow() - start_time).total_seconds()

    api_logger.info(f"Analysis complete in {execution_time:.2f}s with {step_count} steps")
    api_logger.info("-" * 50)

    return {
        "status": "completed",
        "execution_time_seconds": execution_time,
        "steps": step_count,
        "context_extracted": context.extracted_labels if context else None,
        "suggested_query": context.suggested_logql if context else None,
        "remediate": bool(context.remediate) if context else False,
        "remediation_namespace": context.remediation_namespace if context else None,
        "analysis": analysis_parts,
        "timestamp": datetime.utcnow().isoformat(),
    }


@app.post("/webhook")
async def webhook_flexible(request: Request, background_tasks: BackgroundTasks):
    """
    Receive any webhook payload and trigger analysis.
    """
    api_logger.info("=" * 50)
    api_logger.info("WEBHOOK RECEIVED")
    api_logger.info("=" * 50)

    if not graph:
        api_logger.error("Agent not initialized")
        raise HTTPException(status_code=503, detail="Agent not initialized")

    # Accept raw JSON body
    try:
        body = await request.json()
        api_logger.info(f"Webhook payload: {json.dumps(body, default=str)[:300]}...")
    except Exception as e:
        api_logger.error(f"Invalid JSON: {e}")
        raise HTTPException(status_code=400, detail=f"Invalid JSON: {str(e)}")

    # Parse whatever we received
    api_logger.info("Parsing webhook payload...")
    contexts = parse_webhook(body)

    api_logger.info(f"Parsed {len(contexts)} alert context(s)")
    for i, ctx in enumerate(contexts):
        api_logger.info(f"  Context {i + 1}: {ctx.extracted_labels}")

    _apply_webhook_remediation_flags(contexts, body)

    if not contexts:
        api_logger.info("No actionable alerts found")
        return {
            "status": "ok",
            "message": "No actionable alerts found",
            "alerts_processed": 0,
        }

    # Schedule background analysis
    analysis_ids = []
    for i, context in enumerate(contexts):
        alert_id = f"alert-{datetime.utcnow().timestamp()}-{i}"
        analysis_ids.append(alert_id)
        api_logger.info(f"Scheduling background analysis: {alert_id}")
        background_tasks.add_task(run_alert_analysis, alert_id, context)

    api_logger.info(f"Webhook processed, {len(analysis_ids)} analysis tasks scheduled")
    api_logger.info("-" * 50)

    return {
        "status": "accepted",
        "message": f"Analysis triggered for {len(contexts)} alert(s)",
        "alerts_processed": len(contexts),
        "analysis_ids": analysis_ids,
        "extracted_labels": [c.extracted_labels for c in contexts],
    }


@app.post("/webhook/sync")
async def webhook_sync(request: Request):
    """
    Receive webhook and analyze synchronously (blocking).
    Returns structured insights format.
    """
    api_logger.info("=" * 50)
    api_logger.info("SYNC WEBHOOK RECEIVED")
    api_logger.info("=" * 50)

    if not graph:
        raise HTTPException(status_code=503, detail="Agent not initialized")

    try:
        body = await request.json()
        api_logger.info(f"Payload: {json.dumps(body, default=str)[:300]}...")
    except Exception as e:
        api_logger.error(f"Invalid JSON: {e}")
        raise HTTPException(status_code=400, detail=f"Invalid JSON: {str(e)}")

    contexts = parse_webhook(body)
    _apply_webhook_remediation_flags(contexts, body)

    if not contexts:
        return {
            "insights": [],
            "resolution_summary": "No actionable alerts found in the webhook payload",
            "updated_at": datetime.utcnow().isoformat() + "Z",
        }

    # Aggregate insights from all alerts
    all_insights = []
    resolution_summaries = []

    for i, context in enumerate(contexts):
        api_logger.info(f"Analyzing alert {i + 1}/{len(contexts)}")
        result = await run_alert_analysis_sync(context)
        all_insights.extend(result.get("insights", []))
        if result.get("resolution_summary"):
            resolution_summaries.append(result["resolution_summary"])

    api_logger.info(f"Sync analysis complete: {len(contexts)} alerts, {len(all_insights)} insights")
    api_logger.info("-" * 50)

    return {
        "insights": all_insights,
        "resolution_summary": " ".join(resolution_summaries)
        if resolution_summaries
        else "Analysis complete",
        "updated_at": datetime.utcnow().isoformat() + "Z",
    }


@app.get("/analysis/{analysis_id}")
async def get_analysis_result(analysis_id: str):
    """Get background analysis result."""
    api_logger.info(f"Fetching analysis result: {analysis_id}")

    if analysis_id not in analysis_results:
        api_logger.warning(f"Analysis not found: {analysis_id}")
        raise HTTPException(status_code=404, detail="Analysis not found")

    return analysis_results[analysis_id]


# --- Analysis Functions ---
async def run_alert_analysis(alert_id: str, context: AnalysisContext):
    """Run analysis in background."""
    global analysis_results

    api_logger.info(f"Background analysis started: {alert_id}")

    analysis_results[alert_id] = {
        "status": "running",
        "started_at": datetime.utcnow().isoformat(),
        "labels": context.extracted_labels,
    }

    try:
        result = await run_alert_analysis_sync(context)
        analysis_results[alert_id] = {
            "status": "completed",
            "completed_at": datetime.utcnow().isoformat(),
            **result,
        }
        api_logger.info(f"Background analysis completed: {alert_id}")
    except Exception as e:
        api_logger.error(f"Background analysis failed: {alert_id} - {e}")
        analysis_results[alert_id] = {
            "status": "failed",
            "error": str(e),
            "failed_at": datetime.utcnow().isoformat(),
        }


async def run_alert_analysis_sync(context: AnalysisContext) -> dict:
    """
    Run analysis synchronously.
    Returns structured insights format with tool results.
    """
    api_logger.info("Running synchronous alert analysis...")
    api_logger.info(f"  Labels: {context.extracted_labels}")
    api_logger.info(f"  Suggested LogQL: {context.suggested_logql}")
    cfg = get_config()
    if context.remediate:
        ns = context.remediation_namespace or cfg.remediation_namespace
        api_logger.info(f"  Remediation enabled for namespace: {ns}")

    remediation_block = ""
    if context.remediate:
        ns = context.remediation_namespace or cfg.remediation_namespace
        remediation_block = f"""
REMEDIATION: Automated Kubernetes changes are authorized only in namespace `{ns}`.
After root-cause analysis, perform mutating actions only in that namespace when appropriate; verify workload health after any change.

"""

    # Create task for the agent
    task = f"""Investigate this alert and provide root cause analysis:
{remediation_block}
{context.alert_summary}

Instructions:
1. Use the suggested LogQL query or construct your own from the labels
2. Query relevant metrics based on the alert type
3. Identify the root cause
4. Provide actionable recommendations
"""

    # Build graph with context
    api_logger.info("Building static graph with context...")
    static_graph = build_static_graph(mcp_tools, context)

    inputs = {
        "messages": [HumanMessage(content=task)],
        "context": context,
        "specialist_invocation_count": 0,
    }

    # Track tool results and agent analyses separately
    log_tool_results = []
    metric_tool_results = []
    kubernetes_tool_results = []
    log_report = None
    metric_report = None
    kubernetes_report = None
    log_report_envelope = None
    metric_report_envelope = None
    kubernetes_report_envelope = None
    final_summary = None
    step_count = 0

    api_logger.info("Executing graph...")
    try:
        async for output in static_graph.astream(inputs, config=_graph_stream_config()):
            step_count += 1
            enforce_graph_step_limit(step_count, get_config().diagnosis_graph_step_limit)
            api_logger.info(f"  Step {step_count}: {list(output.keys())}")

            for node_name, value in output.items():
                # Capture tool results from the state
                if value.get("tool_results"):
                    tool_res = value["tool_results"]
                    is_k8s_node = node_name == "KubernetesAgent"
                    if tool_res.get("log"):
                        log_tool_results.extend(tool_res["log"])
                        api_logger.info(f"    Captured {len(tool_res['log'])} log tool results")
                    if tool_res.get("metric"):
                        if is_k8s_node:
                            kubernetes_tool_results.extend(tool_res["metric"])
                            api_logger.info(
                                f"    Captured {len(tool_res['metric'])} kubernetes tool results "
                                f"(from metric bucket; node={node_name})"
                            )
                        else:
                            metric_tool_results.extend(tool_res["metric"])
                            api_logger.info(
                                f"    Captured {len(tool_res['metric'])} metric tool results"
                            )
                    if tool_res.get("kubernetes"):
                        kubernetes_tool_results.extend(tool_res["kubernetes"])
                        api_logger.info(
                            f"    Captured {len(tool_res['kubernetes'])} kubernetes tool results"
                        )

                if value.get("worker_reports"):
                    reports = value["worker_reports"]
                    if reports.get("log"):
                        log_report_envelope = _coerce_worker_report_envelope(reports["log"])
                        log_report = log_report_envelope.report
                    if reports.get("metric"):
                        metric_report_envelope = _coerce_worker_report_envelope(reports["metric"])
                        metric_report = metric_report_envelope.report
                    if reports.get("kubernetes"):
                        kubernetes_report_envelope = _coerce_worker_report_envelope(
                            reports["kubernetes"]
                        )
                        kubernetes_report = kubernetes_report_envelope.report

                if value.get("messages"):
                    for msg in value["messages"]:
                        if (
                            node_name == "Supervisor"
                            and isinstance(msg, AIMessage)
                            and msg.content
                            and not getattr(msg, "tool_calls", None)
                        ):
                            final_summary = stringify_ai_content(msg.content)
    except DiagnosisBudgetExceededError as e:
        api_logger.error(f"Graph execution stopped on budget limit: {e}")
        return _budget_error_result(e)
    except Exception as e:
        err = str(e)
        api_logger.error(f"Graph execution failed: {err}")
        if "pod" in err.lower() and "not found" in err.lower():
            return {
                "insights": [
                    {
                        "type": "error",
                        "key": "Kubernetes object changed during analysis",
                        "value": "Pod referenced by alert no longer exists",
                        "result": err,
                        "description": "The alert referenced a pod name that no longer existed at query time (likely recreated during rollout/recovery). Retry using deployment-level selectors or refresh current pods before querying pod-specific details.",
                    }
                ],
                "resolution_summary": "Alert reached the agent, but analysis hit a stale pod reference because the pod was replaced. Re-run analysis with current pods or use deployment-level queries.",
            }
        return {
            "insights": [
                {
                    "type": "error",
                    "key": "Agent analysis execution failed",
                    "value": "Workflow execution error",
                    "result": err,
                    "description": "The agent workflow failed while executing tool calls.",
                }
            ],
            "resolution_summary": f"Agent execution failed: {err}",
        }

    # Build insights array
    insights = []

    if log_report or log_tool_results:
        insights.append(_build_insight("log", log_report, log_tool_results, log_report_envelope))

    if metric_report or metric_tool_results:
        insights.append(
            _build_insight("metric", metric_report, metric_tool_results, metric_report_envelope)
        )

    if kubernetes_report or kubernetes_tool_results:
        insights.append(
            _build_insight(
                "kubernetes",
                kubernetes_report,
                kubernetes_tool_results,
                kubernetes_report_envelope,
            )
        )

    api_logger.info(f"Analysis complete in {step_count} steps, {len(insights)} insights")

    return {
        "insights": insights,
        "resolution_summary": _clean_summary(final_summary),
    }


def _coerce_worker_report_envelope(report: Any) -> WorkerReportEnvelope:
    return (
        report
        if isinstance(report, WorkerReportEnvelope)
        else WorkerReportEnvelope.model_validate(report)
    )


def _build_insight(
    insight_type: str,
    report: WorkerReport | None,
    tool_results: list,
    report_envelope: WorkerReportEnvelope | None = None,
) -> dict[str, str]:
    default_key = (
        "Log analysis"
        if insight_type == "log"
        else "Metrics analysis"
        if insight_type == "metric"
        else "Kubernetes analysis"
    )
    value = (
        report.summary
        if report
        else (
            f"{len(tool_results)} tool response(s) available"
            if tool_results
            else "No worker summary available"
        )
    )
    description = (
        "\n".join(f"- [{item.source}] {item.detail}" for item in report.evidence)
        if report and report.evidence
        else "No structured evidence provided."
    )
    if report:
        description = f"{description}\nConfidence: {report.confidence}"
    if report_envelope and not report_envelope.valid:
        description = (
            "Structured worker output was invalid JSON and fell back to a default low-confidence report.\n"
            f"{description}"
        )
    return {
        "type": insight_type,
        "key": default_key,
        "value": value[:150] + "..." if len(value) > 150 else value,
        "result": _format_tool_results(tool_results),
        "description": description[:1500] + "..." if len(description) > 1500 else description,
    }


def _parse_structured_output(content: str) -> dict:
    """
    Parse structured output from agent in format:
    KEY: <title>
    VALUE: <summary>
    DESCRIPTION: <detailed analysis>
    """
    import re

    result = {"key": None, "value": None, "description": None}

    if not content:
        return result

    # Remove [AgentName] prefix
    content = re.sub(r"^\[.*?\]\s*", "", content)

    # Try to extract KEY
    key_match = re.search(
        r"KEY:\s*(.+?)(?=\n(?:VALUE:|DESCRIPTION:)|$)", content, re.IGNORECASE | re.DOTALL
    )
    if key_match:
        result["key"] = key_match.group(1).strip()

    # Try to extract VALUE
    value_match = re.search(
        r"VALUE:\s*(.+?)(?=\n(?:DESCRIPTION:)|$)", content, re.IGNORECASE | re.DOTALL
    )
    if value_match:
        result["value"] = value_match.group(1).strip()

    # Try to extract DESCRIPTION
    desc_match = re.search(r"DESCRIPTION:\s*(.+)", content, re.IGNORECASE | re.DOTALL)
    if desc_match:
        result["description"] = desc_match.group(1).strip()

    return result


def _extract_action_title(content: str, insight_type: str) -> str:
    """Extract action title from structured or unstructured content."""
    if not content:
        return f"No {insight_type} data available"

    # Try structured format first
    parsed = _parse_structured_output(content)
    if parsed["key"]:
        return parsed["key"]

    # Fallback to keyword detection
    content_lower = content.lower()

    if insight_type == "log":
        if "error" in content_lower:
            if "database" in content_lower or "connection" in content_lower:
                return "Database Connection Errors"
            elif "timeout" in content_lower:
                return "Timeout Errors"
            else:
                return "Application Errors Found"
        elif "no logs" in content_lower or "no results" in content_lower:
            return "No Error Logs Found"
        return "Log Analysis Complete"

    elif insight_type == "metric":
        if "cpu" in content_lower and "high" in content_lower:
            return "High CPU Usage"
        elif "memory" in content_lower and "high" in content_lower:
            return "High Memory Usage"
        elif "healthy" in content_lower or "normal" in content_lower:
            return "System Health Normal"
        return "Metrics Analysis Complete"

    elif insight_type == "kubernetes":
        if any(
            k in content_lower for k in ("patch", "delete", "scale", "restart", "updated", "mutat")
        ):
            return "Kubernetes change attempted"
        if "pod" in content_lower or "deployment" in content_lower:
            return "Kubernetes workload inspection"
        return "Kubernetes cluster actions"

    return f"{insight_type.capitalize()} Analysis"


def _extract_action_result(content: str) -> str:
    """Extract action result from structured or unstructured content."""
    if not content:
        return "No data available"

    # Try structured format first
    parsed = _parse_structured_output(content)
    if parsed["value"]:
        value = parsed["value"]
        # Truncate if too long
        return value[:150] + "..." if len(value) > 150 else value

    # Fallback: extract first meaningful sentence
    import re

    content = re.sub(r"^\[.*?\]\s*", "", content)

    # Look for counts
    error_count = re.search(r"(\d+)\s*error", content.lower())
    if error_count:
        return f"Found {error_count.group(1)} error(s)"

    # Get first line that's not a header
    lines = content.split("\n")
    for line in lines:
        line = line.strip()
        if line and not line.startswith(("KEY:", "VALUE:", "DESCRIPTION:", "#", "*")):
            clean = line.replace("**", "").replace("*", "")
            return clean[:150] + "..." if len(clean) > 150 else clean

    return "Analysis complete"


def _format_tool_results(results: list) -> str:
    """Format tool results for display."""
    if not results:
        return "No tool results"

    # Combine results
    combined = "\n---\n".join(str(r) for r in results)

    # Try to parse as JSON for prettier output
    try:
        parsed = json.loads(combined)
        return json.dumps(parsed, indent=2)
    except Exception:
        pass

    # Truncate if too long
    if len(combined) > 3000:
        return combined[:3000] + "\n... (truncated)"

    return combined


def _clean_agent_description(content: str) -> str:
    """Extract description from structured or clean unstructured content."""
    if not content:
        return "No analysis available"

    # Try structured format first
    parsed = _parse_structured_output(content)
    if parsed["description"]:
        desc = parsed["description"]
        return desc[:1500] + "..." if len(desc) > 1500 else desc

    # Fallback: clean up content
    import re

    content = re.sub(r"^\[.*?\]\s*", "", content)

    # Remove KEY/VALUE headers if present
    content = re.sub(r"^KEY:.*?\n", "", content, flags=re.IGNORECASE)
    content = re.sub(r"^VALUE:.*?\n", "", content, flags=re.IGNORECASE)

    return content[:1500] + "..." if len(content) > 1500 else content


def _clean_summary(content: str) -> str:
    """Extract resolution summary from supervisor response."""
    if not content:
        return "Analysis complete - review insights for details"

    import re

    # Remove [Supervisor] prefix
    content = re.sub(r"^\[.*?\]\s*", "", content)

    # Look for RESOLUTION SUMMARY section
    summary_match = re.search(r"RESOLUTION SUMMARY:\s*(.+)", content, re.IGNORECASE | re.DOTALL)
    if summary_match:
        summary = summary_match.group(1).strip()
        return summary[:500] + "..." if len(summary) > 500 else summary

    # Fallback: get first paragraph
    paragraphs = content.split("\n\n")
    if paragraphs:
        summary = paragraphs[0].strip()
        return summary[:500] + "..." if len(summary) > 500 else summary

    return content[:500] if len(content) > 500 else content


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host="0.0.0.0", port=8000)
