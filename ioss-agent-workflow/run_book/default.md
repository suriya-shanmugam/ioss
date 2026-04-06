# Default runbook

1. Treat `diagnosis_context` as complete input. Do not gather fresh logs, metrics, or other diagnosis evidence here.
2. Remediate with the smallest Kubernetes MCP mutation that fits the diagnosis.
3. If stuck, stop execution and summarize the blocker for escalation.
