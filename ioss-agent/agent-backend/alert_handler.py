"""
Flexible alert handler - accepts any format and extracts what it can.
The agent will interpret the data and decide what queries to run.
"""
from typing import Dict, List, Any, Optional, Tuple
from datetime import datetime, timedelta

from models import AnalysisContext
from config import get_config


# Common label mappings (best effort - agent will handle missing data)
LABEL_MAPPINGS = {
    # App/Service identification
    "app": "service_name",
    "service": "service_name",
    "service_name": "service_name",
    "application": "service_name",
    
    # Kubernetes metadata
    "namespace": "k8s_namespace_name",
    "pod": "k8s_pod_name",
    "pod_name": "k8s_pod_name",
    "node": "k8s_node_name",
    "node_name": "k8s_node_name",
    "deployment": "k8s_deployment_name",
    "container": "container",
    
    # Direct OTEL mappings
    "k8s.namespace.name": "k8s_namespace_name",
    "k8s.pod.name": "k8s_pod_name",
    "k8s.node.name": "k8s_node_name",
    "k8s.deployment.name": "k8s_deployment_name",
}


def extract_labels(data: Dict[str, Any], path: str = "") -> Dict[str, str]:
    """
    Recursively extract label-like key-value pairs from any dict structure.
    """
    labels = {}
    
    for key, value in data.items():
        if isinstance(value, str):
            # Map to Loki label if we recognize it
            loki_key = LABEL_MAPPINGS.get(key.lower(), key.replace(".", "_").replace("-", "_"))
            labels[loki_key] = value
        elif isinstance(value, dict):
            # Recurse into nested dicts
            nested = extract_labels(value, f"{path}.{key}" if path else key)
            labels.update(nested)
    
    return labels


def find_in_data(data: Dict[str, Any], *keys: str) -> Optional[str]:
    """
    Find a value in nested dict by trying multiple possible keys.
    """
    for key in keys:
        # Try direct access
        if key in data:
            val = data[key]
            if isinstance(val, str):
                return val
            elif isinstance(val, dict):
                continue
        
        # Try nested access (e.g., "labels.alertname")
        parts = key.split(".")
        current = data
        for part in parts:
            if isinstance(current, dict) and part in current:
                current = current[part]
            else:
                current = None
                break
        if isinstance(current, str):
            return current
    
    return None


def build_logql_from_labels(labels: Dict[str, str]) -> str:
    """
    Build a LogQL query from extracted labels.
    Returns a basic query that the agent can refine.
    """
    if not labels:
        return '{level=~"ERROR|WARNING"}'
    
    # Filter to only use recognized Loki labels
    valid_loki_labels = [
        "service_name", "k8s_namespace_name", "k8s_pod_name", 
        "k8s_node_name", "k8s_deployment_name", "level"
    ]
    
    parts = []
    for label, value in labels.items():
        if label in valid_loki_labels or label.startswith("k8s_"):
            # Use regex for pod names (they often have random suffixes)
            if "pod" in label and "-" in value:
                pod_prefix = value.rsplit("-", 2)[0] if value.count("-") >= 2 else value
                parts.append(f'{label}=~"{pod_prefix}.*"')
            else:
                parts.append(f'{label}="{value}"')
    
    # Always include error/warning filter
    parts.append('level=~"ERROR|WARNING"')
    
    return "{" + ", ".join(parts) + "}"


def create_alert_summary(data: Dict[str, Any], labels: Dict[str, str]) -> str:
    """
    Create a human-readable summary of the alert for the agent.
    Includes all available information.
    """
    lines = ["## Alert Information", ""]
    
    # Try to find common fields
    alert_name = find_in_data(data, "alertname", "labels.alertname", "alert_name", "name")
    severity = find_in_data(data, "severity", "labels.severity", "priority", "level")
    status = find_in_data(data, "status", "state", "alerts.0.status")
    description = find_in_data(data, "description", "annotations.description", "message", "summary", "annotations.summary")
    
    if alert_name:
        lines.append(f"**Alert Name:** {alert_name}")
    if severity:
        lines.append(f"**Severity:** {severity}")
    if status:
        lines.append(f"**Status:** {status}")
    if description:
        lines.append(f"**Description:** {description}")
    
    # Add extracted labels
    if labels:
        lines.extend(["", "### Extracted Labels (for queries)"])
        for k, v in labels.items():
            lines.append(f"- {k}: {v}")
    
    # Add raw data summary
    lines.extend(["", "### Raw Alert Data"])
    lines.append("```json")
    import json
    lines.append(json.dumps(data, indent=2, default=str)[:2000])  # Limit size
    if len(json.dumps(data, default=str)) > 2000:
        lines.append("... (truncated)")
    lines.append("```")
    
    return "\n".join(lines)


def parse_alert_data(data: Any) -> AnalysisContext:
    """
    Parse any alert data format and create analysis context.
    
    Accepts:
    - Alertmanager webhook format
    - Single alert object
    - List of alerts
    - Any dict with alert-like data
    
    The agent will interpret whatever we can extract.
    """
    # Normalize input to dict
    if isinstance(data, str):
        import json
        try:
            data = json.loads(data)
        except:
            data = {"message": data}
    
    if not isinstance(data, dict):
        data = {"data": data}
    
    # Handle Alertmanager format (has "alerts" array)
    if "alerts" in data and isinstance(data["alerts"], list) and data["alerts"]:
        # Take the first alert, but keep reference to all
        first_alert = data["alerts"][0]
        raw_alert = {**data, "_first_alert": first_alert}
        
        # Extract labels from the first alert
        alert_labels = first_alert.get("labels", {})
        alert_annotations = first_alert.get("annotations", {})
        labels = extract_labels({**alert_labels, **alert_annotations})
    else:
        # Single alert or unknown format
        raw_alert = data
        labels = extract_labels(data)
    
    # Build suggested LogQL
    suggested_logql = build_logql_from_labels(labels)
    
    # Calculate time range - use Prometheus-compatible format
    # Prometheus accepts: "now", "now-1h", or Unix timestamps
    time_start = "now-1h"
    time_end = "now"
    
    # Try to calculate relative time based on alert timing
    starts_at = find_in_data(data, "startsAt", "starts_at", "start_time", "alerts.0.startsAt")
    if starts_at:
        try:
            alert_time = datetime.fromisoformat(starts_at.replace("Z", "+00:00"))
            now = datetime.utcnow()
            # Calculate how long ago the alert started
            delta = now - alert_time.replace(tzinfo=None)
            minutes_ago = int(delta.total_seconds() / 60) + 15  # Add 15 min buffer
            if minutes_ago < 60:
                time_start = f"now-{minutes_ago}m"
            elif minutes_ago < 1440:  # Less than 24 hours
                hours_ago = minutes_ago // 60 + 1
                time_start = f"now-{hours_ago}h"
            else:
                days_ago = minutes_ago // 1440 + 1
                time_start = f"now-{days_ago}d"
        except:
            pass  # Keep default "now-1h"
    
    # Create summary for agent
    alert_summary = create_alert_summary(raw_alert, labels)
    
    return AnalysisContext(
        raw_alert=raw_alert,
        extracted_labels=labels,
        suggested_logql=suggested_logql,
        suggested_promql=[],  # Let agent decide based on alert type
        time_range_start=time_start,
        time_range_end=time_end,
        alert_summary=alert_summary,
    )


def parse_webhook(webhook_data: Any) -> List[AnalysisContext]:
    """
    Parse webhook data and return analysis contexts.
    Handles multiple alerts if present.
    """
    if isinstance(webhook_data, str):
        import json
        try:
            webhook_data = json.loads(webhook_data)
        except:
            return [parse_alert_data({"message": webhook_data})]
    
    if not isinstance(webhook_data, dict):
        return [parse_alert_data({"data": webhook_data})]
    
    # Handle Alertmanager format with multiple alerts
    if "alerts" in webhook_data and isinstance(webhook_data["alerts"], list):
        contexts = []
        for alert in webhook_data["alerts"]:
            # Only process firing alerts by default, but don't fail on others
            status = alert.get("status", "").lower()
            if status != "resolved":  # Process firing and unknown status
                # Create a mini-webhook with single alert for context
                single_webhook = {**webhook_data, "alerts": [alert]}
                contexts.append(parse_alert_data(single_webhook))
        return contexts if contexts else [parse_alert_data(webhook_data)]
    
    # Single alert or unknown format
    return [parse_alert_data(webhook_data)]
