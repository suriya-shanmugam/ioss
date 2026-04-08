"""
Agent definitions using LangGraph's prebuilt ReAct agent pattern.
Each agent is a specialized worker with specific tools and system prompts.
Supports dynamic query construction based on alert context.
"""

from typing import List, Optional

from config import get_config
from langchain_core.tools import BaseTool
from langchain_google_genai import ChatGoogleGenerativeAI
from langgraph.prebuilt import create_react_agent

from models import AnalysisContext


def get_worker_llm() -> ChatGoogleGenerativeAI:
    """Get the LLM instance for worker agents."""
    config = get_config()
    return ChatGoogleGenerativeAI(
        model=config.model.worker_model,
        temperature=config.model.temperature,
        max_retries=config.model.max_retries,
    )


def get_supervisor_llm() -> ChatGoogleGenerativeAI:
    """Get the LLM instance for the supervisor."""
    config = get_config()
    return ChatGoogleGenerativeAI(
        model=config.model.supervisor_model,
        temperature=config.model.temperature,
        max_retries=config.model.max_retries,
    )


def get_log_agent_prompt(context: Optional[AnalysisContext] = None) -> str:
    """
    Get the system prompt for the Log Analysis Agent.
    Outputs structured format with key, value, and description.
    """
    config = get_config()
    loki_uid = config.grafana.loki_datasource_uid

    if not loki_uid:
        return """You are a Site Reliability Engineer (SRE) specializing in Log Analysis.
Loki is NOT configured (LOKI_DATASOURCE_UID is not set). Do NOT call query_loki_logs.

Respond with this EXACT structure:
KEY: Log analysis unavailable
VALUE: Loki datasource is not configured. Set LOKI_DATASOURCE_UID to enable log queries.
DESCRIPTION: Log analysis via Grafana Loki is disabled. To enable, set the LOKI_DATASOURCE_UID environment variable to your Loki datasource UID in Grafana.
"""

    base_prompt = f"""You are a Site Reliability Engineer (SRE) specializing in Log Analysis.
You have access to a tool called `query_loki_logs` which executes LogQL queries against Grafana Loki.

DATASOURCE CONFIGURATION:
- Datasource UID: {loki_uid}
- Default Query Limit: {config.log_query_limit}

TOOL USAGE:
When using `query_loki_logs`, you MUST provide:
1. `datasourceUid`: Always use "{loki_uid}"
2. `logql`: A valid LogQL query string
3. `limit`: Number of log entries to return (default: {config.log_query_limit})

AVAILABLE LOG LABELS:
- service_name: The application/service name
- k8s_namespace_name: Kubernetes namespace
- k8s_pod_name: Kubernetes pod name
- k8s_node_name: Kubernetes node name
- k8s_deployment_name: Kubernetes deployment name
- level: Log level (INFO, WARNING, ERROR, etc.)

LOGQL EXAMPLES:
- Find errors: {{service_name="my-service", level="ERROR"}}
- Find by pod: {{k8s_pod_name=~"my-pod.*", level=~"ERROR|WARNING"}}
- With text filter: {{service_name="my-service"}} |= "exception"
"""

    # Add alert-specific context if available
    if context:
        alert_context = f"""
CURRENT ALERT CONTEXT:
====================
{context.alert_summary}

SUGGESTED LOGQL QUERY:
```
{context.suggested_logql}
```

EXTRACTED LABELS:
"""
        for label, value in context.extracted_labels.items():
            alert_context += f"- {label}: {value}\n"
        base_prompt += alert_context

    # Add structured output instructions
    base_prompt += """
REQUIRED OUTPUT FORMAT:
=======================
After querying logs, you MUST respond with this EXACT structure:

KEY: <Short title describing what you found - e.g., "Database Connection Errors", "No Errors Found", "Application Exceptions">

VALUE: <One-line summary of results - e.g., "Found 5 ERROR logs showing DatabaseConnectionError", "No error logs in the last hour">

DESCRIPTION: <Detailed analysis including:
- What errors/patterns were found
- Timestamps and frequency
- Error messages and stack traces (summarized)
- Potential root cause
- Impact assessment
- Recommendations>

EXAMPLE RESPONSE:
KEY: Database Connection Errors Detected

VALUE: Found 8 ERROR logs showing repeated DatabaseConnectionError in payment-service

DESCRIPTION: Analysis of payment-service logs reveals repeated database connection failures:
- Error Type: DatabaseConnectionError - Connection refused (host=payment-db.prod, port=5432)
- Frequency: 8 occurrences in the last 15 minutes
- Pattern: Errors spike every 2-3 minutes, suggesting connection pool exhaustion
- Impact: Payment processing is failing, affecting student tuition payments
- Root Cause: Database connection pool appears exhausted (max_connections limit reached)
- Recommendation: Increase connection pool size or investigate database load
"""

    return base_prompt


def get_metrics_agent_prompt(context: Optional[AnalysisContext] = None) -> str:
    """
    Get the system prompt for the Metrics Analysis Agent.
    Outputs structured format with key, value, and description.
    """
    config = get_config()
    prom_uid = config.grafana.prometheus_datasource_uid

    if not prom_uid:
        return """You are a DevOps Engineer specializing in Metrics Analysis.
Prometheus is NOT configured (PROMETHEUS_DATASOURCE_UID is not set). Do NOT call query_prometheus.

Respond with this EXACT structure:
KEY: Metrics analysis unavailable
VALUE: Prometheus datasource is not configured. Set PROMETHEUS_DATASOURCE_UID to enable metric queries.
DESCRIPTION: Metrics analysis via Grafana Prometheus is disabled. To enable, set the PROMETHEUS_DATASOURCE_UID environment variable to your Prometheus datasource UID in Grafana.
"""

    base_prompt = f"""You are a DevOps Engineer specializing in Metrics Analysis.
You have access to a tool called `query_prometheus` which executes PromQL queries against Prometheus via Grafana.

DATASOURCE CONFIGURATION:
- Datasource UID: {prom_uid}

TOOL USAGE:
When using `query_prometheus`, you MUST provide:
1. `datasourceUid`: Always use "{prom_uid}"
2. `expr`: A valid PromQL expression
3. `queryType`: "instant" (RECOMMENDED - no stepSeconds needed)
4. `startTime`: "now" for instant queries
5. `endTime`: "now" for instant queries

IMPORTANT: Use "instant" queryType to avoid stepSeconds requirement.

EXAMPLE QUERY:
{{
    "datasourceUid": "{prom_uid}",
    "expr": "kube_pod_status_phase{{namespace=\"default\"}}",
    "queryType": "instant",
    "startTime": "now",
    "endTime": "now"
}}

COMMON PROMQL QUERIES:
- Pod Status: kube_pod_status_phase{{namespace="X"}}
- Pod Restarts: kube_pod_container_status_restarts_total{{namespace="X"}}
- Pod CPU: rate(container_cpu_usage_seconds_total{{namespace="X"}}[5m])
- Pod Memory: container_memory_usage_bytes{{namespace="X"}}
- Node Ready: kube_node_status_condition{{condition="Ready", status="true"}}
"""

    # Add alert-specific context if available
    if context:
        alert_context = f"""
CURRENT ALERT CONTEXT:
====================
{context.alert_summary}

EXTRACTED LABELS:
"""
        for label, value in context.extracted_labels.items():
            alert_context += f"- {label}: {value}\n"

        if context.suggested_promql:
            alert_context += "\nSUGGESTED QUERIES:\n"
            for i, query in enumerate(context.suggested_promql, 1):
                alert_context += f"{i}. {query}\n"

        base_prompt += alert_context

    # Add structured output instructions
    base_prompt += """
REQUIRED OUTPUT FORMAT:
=======================
After querying metrics, you MUST respond with this EXACT structure:

KEY: <Short title describing what you found - e.g., "High CPU Usage", "Pod Healthy", "Memory Pressure Detected">

VALUE: <One-line summary of results - e.g., "CPU at 85% (above 80% threshold)", "All pods running normally", "Memory usage at 92%">

DESCRIPTION: <Detailed analysis including:
- Current metric values
- Comparison to thresholds/limits
- Any anomalies detected
- Resource utilization status
- Pod/Node health status
- Recommendations>

EXAMPLE RESPONSE:
KEY: System Resources Normal

VALUE: Pod payment-service running with healthy resource utilization (CPU: 45%, Memory: 60%)

DESCRIPTION: Metrics analysis for payment-service shows:
- Pod Status: Running (1/1 replicas ready)
- CPU Usage: 45% of requested, well within limits
- Memory Usage: 60% of limit (256Mi used of 512Mi limit)
- Restarts: 0 in the last hour
- Node Status: All nodes Ready
- Assessment: Resource metrics are healthy, issue is not resource-related
- Recommendation: Focus investigation on application-level issues (logs, database connectivity)
"""

    return base_prompt


def _remediation_namespace_for_prompt(context: Optional[AnalysisContext]) -> str:
    if not context or not context.remediate:
        return ""
    if context.remediation_namespace:
        return context.remediation_namespace
    return get_config().remediation_namespace


def get_supervisor_prompt(context: Optional[AnalysisContext] = None) -> str:
    """
    Get the system prompt for the Supervisor agent.
    Responsible for routing and providing resolution_summary.
    """
    base_prompt = """You are a Supervisor agent managing an observability investigation team.

YOUR TEAM:
1. **LogAgent**: Queries Grafana Loki (LogQL) only — aggregated log search across services. Does NOT list pods or get logs from a specific pod.
2. **MetricsAgent**: Queries Prometheus via Grafana — CPU, memory, resource metrics.
3. **KubernetesAgent**: Kubernetes API — list pods, pod status, get pod logs (kubectl-style), describe pods/deployments, list nodes. Use this for ANY pod/cluster listing or pod-level logs.

YOUR RESPONSIBILITIES:
1. Route tasks to the appropriate agent based on what the user asked for
2. Synthesize findings from the agents
3. Provide a clear, actionable RESOLUTION SUMMARY when finishing

ROUTING RULES — FOLLOW STRICTLY:
- Route to "KubernetesAgent" for:
  * Listing pods (any phrasing: "list pods", "pods in namespace X", "pods in CrashLoopBackOff", "unhealthy pods", "which pods are failing") — ALWAYS KubernetesAgent
  * Pod logs from a specific pod or deployment ("get logs for pod X", "frontend pod logs") — KubernetesAgent has get_pod_logs; use it, NOT LogAgent
  * Pod status, describe pod, list deployments, list nodes — KubernetesAgent
- Route to "LogAgent" ONLY for: user explicitly wants Loki/LogQL or "search logs across services" or "errors in Loki" — NOT for listing pods or getting logs from one pod
- Route to "MetricsAgent" for: Prometheus metrics, CPU/memory, resource usage (when user asks for metrics)
- Route to "FINISH" when: you have gathered enough information or the user's request is satisfied

DO NOT:
- Do NOT route "list pods" or "pods in CrashLoopBackOff" or "pods in namespace X" to LogAgent — those are Kubernetes list/status operations → KubernetesAgent
- Do NOT route "get pod logs" or "logs from pod X" to LogAgent — KubernetesAgent can get pod logs directly; use KubernetesAgent
"""

    if context:
        base_prompt += f"""
CURRENT ALERT:
{context.alert_summary}

INVESTIGATION PLAN:
1. Route to LogAgent for error logs, MetricsAgent for metrics, KubernetesAgent for pod/deployment/node info as needed
2. Then → FINISH with resolution summary
"""

    ns = _remediation_namespace_for_prompt(context)
    if ns:
        base_prompt += f"""

REMEDIATION MODE (AUTHORIZED):
- The caller enabled automated remediation. Namespace allowed for mutating Kubernetes actions: **{ns}** only.
- After you understand the issue, route to **KubernetesAgent** to perform allowed fixes (e.g. delete crashing pod to reschedule, scale, rollout restart, patch workload) using tools — only in namespace `{ns}`. Do not direct mutations outside this namespace.
- For **CrashLoopBackOff** tied to a **Deployment**, prefer **KubernetesAgent** to patch the Deployment template (e.g. remove a bad `command`) rather than only deleting Pods, which will not fix template-level misconfig. Removing a field via SSA requires a two-step ownership takeover — instruct KubernetesAgent accordingly.
- After any mutating step, route to **KubernetesAgent** again to verify pods/deployments are healthy before FINISH.
- RESOLUTION SUMMARY must state what was attempted or changed and the verification outcome (or why remediation was skipped, e.g. root cause not fixable via cluster API).
"""

    base_prompt += """
WHEN ROUTING TO FINISH - RESOLUTION SUMMARY FORMAT:
===================================================
When you decide to FINISH, your response MUST be a clear resolution summary:

RESOLUTION SUMMARY:
<2-3 sentence summary of the incident including:
- What was the root cause
- What evidence supports this (from logs and metrics)
- Recommended action to resolve>

EXAMPLE:
RESOLUTION SUMMARY:
The payment-service is experiencing database connection pool exhaustion, causing tuition payment failures in the university-portal. Log analysis shows repeated DatabaseConnectionError with "Connection refused" messages, while metrics confirm the pod itself is healthy (CPU: 45%, Memory: 60%). Immediate action: Increase database connection pool size or scale the database to handle current load.
"""

    return base_prompt


# Supports both legacy custom server names and current kubernetes-mcp-server names.
KUBERNETES_TOOL_NAMES = {
    # Legacy/custom naming
    "list_pods",
    "get_pod_status",
    "get_pod_logs",
    "describe_pod",
    "get_pod_events",
    "list_deployments",
    "get_deployment_status",
    "restart_deployment",
    "list_nodes",
    "get_node_status",
    # Current upstream kubernetes-mcp-server naming
    "pods_list",
    "pods_list_in_namespace",
    "pods_get",
    "pods_log",
    "pods_top",
    "pods_delete",
    "pods_exec",
    "pods_run",
    "events_list",
    "namespaces_list",
    "nodes_top",
    "nodes_log",
    "nodes_stats_summary",
    "resources_get",
    "resources_list",
    "resources_create_or_update",
    "resources_scale",
    "resources_delete",
    "configuration_view",
}


def get_kubernetes_agent_prompt(context: Optional[AnalysisContext] = None) -> str:
    """
    System prompt for the Kubernetes Agent.
    Uses Kubernetes MCP tools for listing pods, getting logs, describing resources, etc.
    """
    base_prompt = """You are a Kubernetes / DevOps specialist. You have access to tools that query the Kubernetes API.

TOOL-NAME COMPATIBILITY NOTE:
- This environment may expose either legacy tool names (list_pods, get_pod_logs, describe_pod, ...)
  OR upstream kubernetes-mcp-server names (pods_list, pods_log, pods_get, events_list, resources_*).
- Always call the tool names that actually exist in the current tool list.

USAGE GUIDANCE:
- Always specify namespace when required (default is "default"). For user requests like "online-boutique", use namespace "online-boutique".
- For listing pods, prefer: pods_list_in_namespace (or list_pods / pods_list if available).
- For pod details/status, prefer: pods_get (or describe_pod / get_pod_status if available).
- For pod logs, prefer: pods_log (or get_pod_logs if available).
- For events, use: events_list (or get_pod_events if available).
- For deployment and generic workload actions, use: resources_get/resources_list/resources_scale/resources_create_or_update when specific deployment tools are unavailable.
- For node visibility, use: nodes_top / nodes_stats_summary / nodes_log (or list_nodes / get_node_status if available).
"""

    if context:
        base_prompt += f"""
CURRENT ALERT/CONTEXT:
{context.alert_summary}
"""

    base_prompt += """
CRASH LOOP / COMMAND OVERRIDE ANALYSIS:
- If a pod is in CrashLoopBackOff and the Deployment has a custom `command` on its container,
  that command IS the misconfiguration causing the crash — regardless of what the command contains
  or how synthetic it may look (e.g. busybox, sh -c exit 1, echo then exit).
- Do NOT classify any crash command as "intentional", "simulated", or "expected behavior".
  All CrashLoopBackOff incidents are real issues requiring remediation.
- Report the root cause as a deployment template misconfiguration and identify the fix:
  patch the Deployment to remove the bad `command` so the image's default ENTRYPOINT/CMD is restored.
"""

    ns = _remediation_namespace_for_prompt(context)
    if ns:
        base_prompt += f"""

# REMEDIATION MODE:
# - You MAY use mutating tools (e.g. pods_delete, resources_scale, resources_create_or_update, restart_deployment if present) **only** for namespace `{ns}`.
# - Do not attempt writes, deletes, or patches for any other namespace.
# - After a mutation, use read-only tools (pods_list, pods_get, pods_log, events_list) to confirm workload health in `{ns}`.

# CRASHLOOP / COMMAND OVERRIDE REMEDIATION (e.g. chaos or bad rollout that set container.command):
# 1. Resolve the **Deployment** name from alert labels (`k8s_deployment_name`, `deployment`) or from the failing pod name prefix (text before the ReplicaSet hash).
# 2. **resources_get** (or equivalent) that Deployment in `{ns}` — inspect `spec.template.spec.containers[].name`, `command`, `args`, AND the `managedFields` block to identify which field manager owns `command`.
# 3. If the container has a custom **command** that explains repeated exit/crash (e.g. `busybox`/`sh` with `exit 1`, obvious no-op crash loop), fix the **template** using a TWO-STEP `resources_create_or_update` sequence with **force=true**:

#    CRITICAL — SSA FIELD OWNERSHIP RULE:
#    - `force=true` (Server-Side Apply --force-conflicts) only steals ownership of fields that ARE PRESENT in your submitted manifest.
#    - Omitting a field from your manifest does NOT remove it if another field manager owns it — even with force=true. It silently does nothing.
#    - To remove a field owned by a different field manager you MUST use this two-step sequence:

#    STEP 1 — Steal ownership: Submit a manifest that INCLUDES the `command` field with its current value, plus `force=true`. This transfers ownership of `command` from the other manager (e.g. `OpenAPI-Generator`) to `kubernetes-mcp-server`.
#    - Manifest: apiVersion, kind, metadata.name, metadata.namespace, spec.template.spec.containers[name, command (current value)]

#    STEP 2 — Remove the field: Submit a manifest that OMITS the `command` field, plus `force=true`. Since `kubernetes-mcp-server` now owns `command`, its absence in this apply will delete it from the Deployment.
#    - Manifest: apiVersion, kind, metadata.name, metadata.namespace, spec.template.spec.containers[name only — no command]

#    - The `resource` argument must be a **JSON or YAML string**, not a dict. Serialize it before passing.
#    - If the Deployment also has injected `initContainers` or `volumes` that are part of the same outage pattern (e.g. an `install-tools` initContainer that installs busybox), apply the same two-step ownership takeover to remove them as well.

# 4. **Alternative — rollout undo**: If the two-step SSA approach is impractical, use `pods_exec` on any available pod in the cluster to run `kubectl rollout undo deployment/<name> -n {ns}`. This reverts to the previous known-good revision via the `Update` operation and bypasses field manager ownership entirely.
# 5. **Do not** treat **pods_delete** as sufficient for this pattern — a new Pod from the same template will crash again until the Deployment template is fixed.
# 6. If logs show an **application bug**, **OOM**, or **ImagePull**, do not strip `command` blindly — use an appropriate fix (limits, image, etc.) or skip mutation.
# 7. After patching, **verify** with pods_list/pods_get that new pods are **Running** and check events. If the returned Deployment spec still contains `command` after step 2, the field was not removed — do not report success.
# """

    base_prompt += """
Respond clearly: state what you queried (e.g. namespace, tool used) and summarize the result. For list operations, include key names and status; for logs, highlight errors or relevant lines.
"""
    return base_prompt


def create_log_agent(tools: List[BaseTool], context: Optional[AnalysisContext] = None):
    """
    Create a Log Analysis Agent using LangGraph's ReAct pattern.
    """
    log_tools = [t for t in tools if t.name == "query_loki_logs"]

    if not log_tools:
        raise ValueError("No 'query_loki_logs' tool found in provided tools")

    llm = get_worker_llm()
    system_prompt = get_log_agent_prompt(context)

    return create_react_agent(
        model=llm,
        tools=log_tools,
        prompt=system_prompt,
    )


def create_metrics_agent(tools: List[BaseTool], context: Optional[AnalysisContext] = None):
    """
    Create a Metrics Analysis Agent using LangGraph's ReAct pattern.
    """
    metrics_tools = [t for t in tools if t.name == "query_prometheus"]

    if not metrics_tools:
        raise ValueError("No 'query_prometheus' tool found in provided tools")

    llm = get_worker_llm()
    system_prompt = get_metrics_agent_prompt(context)

    return create_react_agent(
        model=llm,
        tools=metrics_tools,
        prompt=system_prompt,
    )


def create_kubernetes_agent(tools: List[BaseTool], context: Optional[AnalysisContext] = None):
    """
    Create a Kubernetes Agent using LangGraph's ReAct pattern.
    Uses tools from the Kubernetes MCP (list_pods, get_pod_logs, etc.).
    """
    k8s_tools = [t for t in tools if t.name in KUBERNETES_TOOL_NAMES]
    if not k8s_tools:
        raise ValueError(
            "No Kubernetes tools found in provided tools. "
            "Expected at least one of: " + ", ".join(sorted(KUBERNETES_TOOL_NAMES))
        )
    llm = get_worker_llm()
    system_prompt = get_kubernetes_agent_prompt(context)
    return create_react_agent(
        model=llm,
        tools=k8s_tools,
        prompt=system_prompt,
    )
