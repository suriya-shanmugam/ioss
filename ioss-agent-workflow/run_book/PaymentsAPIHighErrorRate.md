# Runbook: PaymentsAPIHighErrorRate

**Intent:** diagnosis is already complete; execute Kubernetes remediation directly with the configured Kubernetes MCP tools.

1. Use `diagnosis_context` as the source of truth for affected namespace, workload, and candidate targets.
2. Choose only mutating Kubernetes remediation tools exposed by the Kubernetes MCP server.
3. Prefer the narrowest action that matches the diagnosis, such as deleting a single bad pod before changing workload-wide state.
