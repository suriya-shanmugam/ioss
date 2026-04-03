# Runbook: PaymentsAPIHighErrorRate

**Intent:** observe first, then fix with **HITL** for any mutation.

1. `get_pod_status` → `get_pod_logs` → `query_metrics` / `query_logs` as needed.
2. Only after that: remediation tools (`restart_deployment`, `delete_pod`, etc.) — each requires approval when criticality is not SAFE.
