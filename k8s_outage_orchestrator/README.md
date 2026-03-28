# K8s Outage Orchestrator

This service injects controlled Kubernetes failures into the `online-boutique` workloads so the alerting and remediation flow can be validated end to end.

## What This Validates

Each scenario validation run should confirm all of the following:

1. The orchestrator can inject the fault into the target workload.
2. The fault manifests in Kubernetes.
3. Grafana evaluates the matching alert rule and marks it as firing.
4. Grafana routes the alert to the `ioss` backend webhook.
5. The `ioss` backend creates an incident from that webhook payload.
6. After the scenario SLA expires without remediation, the orchestrator restores the target to baseline.

## Prerequisites

- Local kubeconfig points at the target cluster.
- Terraform has already applied the Grafana alert rules.
- [terraform.tfvars](./../terraform/terraform.tfvars) contains valid Grafana credentials and URLs.
- The `ioss` backend is deployed and reachable in-cluster.
- The Python virtualenv exists at [`./.venv`](./.venv).

## Important Timing Note

The Grafana rule groups in this repo evaluate every 60 seconds. A scenario can manifest faster than that. For reliable validation, keep polling Grafana while the scenario is active and for a short window afterward.

## Scenario Files

Scenario definitions live in [scenarios/](./scenarios). Each scenario file specifies:

- The target Kubernetes object.
- The target namespace.
- The fault type.
- Fault-specific parameters.
- The SLA timeout used before automatic cleanup starts.

## Generic Validation Workflow

### 1. Capture Baseline

Confirm the target workload is healthy before injecting a fault.

Example:

```bash
kubectl get deploy -n online-boutique
kubectl get pods -n online-boutique
kubectl get pods -n default
```

Identify the current `ioss` backend pod because its logs will be used later to confirm webhook delivery.

### 2. Start the Orchestrator Server

Run the API server in one terminal:

```bash
cd /home/bjacklyn/ioss/k8s_outage_orchestrator
.venv/bin/python -m uvicorn server:app --host 127.0.0.1 --port 8000
```

Wait for:

```text
K8s asyncio client initialized.
Application startup complete.
```

### 3. Start Backend Log Streaming

In a second terminal, stream recent logs from the `ioss` backend pod:

```bash
kubectl logs <backend-pod> -n default --since=5m -f
```

You are watching for:

- `POST /api/alerts/`
- `Created incident`
- `payload:`

### 4. Trigger a Scenario

In a third terminal, run the CLI with the scenario file:

```bash
cd /home/bjacklyn/ioss/k8s_outage_orchestrator
.venv/bin/python cli.py scenarios/<scenario-file>.yaml
```

The CLI should stream state transitions like:

- `PENDING`
- `BASELINE_CHECK`
- `INJECTING`
- `WAITING`
- `MANIFESTED`
- `FAILED` or `RESOLVED`
- `CLEANING_UP`
- `COMPLETED`

`FAILED` is expected when no remediation agent is running. The important part is that cleanup still completes and the workload returns to baseline.

### 5. Verify the Alert in Grafana

Use the Grafana values from [terraform.tfvars](./../terraform/terraform.tfvars).

Check rule evaluation state:

```bash
curl -sS \
  -H "Authorization: Bearer <grafana_mcp_api_key>" \
  "https://<grafana-url>/api/prometheus/grafana/api/v1/rules"
```

This endpoint shows whether the expected alert rule is `firing`, `inactive`, or `normal`.

Check active routed alerts:

```bash
curl -sS \
  -H "Authorization: Bearer <grafana_mcp_api_key>" \
  "https://<grafana-url>/api/alertmanager/grafana/api/v2/alerts"
```

This endpoint confirms the actual alert instance exists in Alertmanager and shows:

- `alertname`
- `startsAt`
- `receivers`
- labels and annotations attached to the alert

### 6. Confirm Backend Receipt

Confirm the backend received the alert webhook:

```bash
kubectl logs <backend-pod> -n default --since=5m | \
  rg "api/alerts|Created incident|payload|Pod"
```

You should see:

- A `POST /api/alerts/` request with `202 Accepted`
- Incident creation
- A payload containing the expected Grafana `alertname`

### 7. Confirm Automatic Cleanup

After the scenario SLA expires, the orchestrator should revert the workload automatically.

Check:

```bash
kubectl get deploy <target-name> -n <target-namespace>
kubectl get pods -n <target-namespace> -l app=<target-name>
```

Success criteria:

- Deployment is healthy again.
- The fault-specific replacement pod or ReplicaSet has been cleaned up.
- The orchestrator prints `COMPLETED`.

## Recommended Validation Checklist Per Scenario

For each scenario, record:

- Scenario file name
- Target deployment or resource
- Expected Grafana alert name
- Time fault was injected
- Time Grafana first showed the alert as firing
- Time backend received the webhook
- Time cleanup completed
- Any mismatches between Kubernetes manifestation and Grafana alert naming

## Notes and Caveats

- The Grafana rule evaluation interval is coarse relative to the orchestrator SLA, so do not assume a short-lived fault will appear immediately.
- Some scenarios may manifest with a Kubernetes runtime error that differs from the user-facing scenario name, while still producing the intended Kubernetes event and Grafana alert.
- The backend payload may not always include every desired label field even when Alertmanager internally has them; verify the actual webhook payload, not just the rule definition.

## Quick Example

```bash
cd /home/bjacklyn/ioss/k8s_outage_orchestrator
.venv/bin/python -m uvicorn server:app --host 127.0.0.1 --port 8000
```

```bash
kubectl logs <backend-pod> -n default --since=5m -f
```

```bash
cd /home/bjacklyn/ioss/k8s_outage_orchestrator
.venv/bin/python cli.py scenarios/<scenario-file>.yaml
```
