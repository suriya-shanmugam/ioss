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
7. The corresponding Grafana alert returns to a non-firing state before the run is considered complete.

## Prerequisites

- Local kubeconfig points at the target cluster.
- Terraform has already applied the Grafana alert rules.
- [terraform.tfvars](./../terraform/terraform.tfvars) contains valid Grafana credentials and URLs.
- The `ioss` backend is deployed and reachable in-cluster.
- The Python virtualenv exists at [`./.venv`](./.venv).

## Important Timing Note

The `K8s-Events` Grafana rule group currently evaluates every 20 seconds. The event-based rules also use a 20 second LogQL lookback and a 60 second outer query range.

The orchestrator server checks Alertmanager internally. It:

- refuses to start a run if the target alert is already active
- waits for the matching alert to actually appear in Alertmanager before marking the fault as `MANIFESTED`
- waits for the alert to clear in Alertmanager before reporting the simulation as `COMPLETED`

Because of that, the server's completion time includes both Kubernetes recovery time and Grafana/Alertmanager clear time.

## Scenario Files

Scenario definitions live in [scenarios/](./scenarios). Each scenario file specifies:

- The target Kubernetes object.
- The target namespace.
- The fault type.
- Fault-specific parameters.
- The SLA timeout used before automatic cleanup starts.

Current scenario layout:

- Generic deployment scenarios:
  - [generic-crashloop.yaml](./scenarios/generic-crashloop.yaml)
  - [generic-endpoints-not-ready.yaml](./scenarios/generic-endpoints-not-ready.yaml)
  - [generic-oomkilled.yaml](./scenarios/generic-oomkilled.yaml)
  - [generic-imagepull.yaml](./scenarios/generic-imagepull.yaml)
  - [generic-pending.yaml](./scenarios/generic-pending.yaml)
  - [generic-pvc-full.yaml](./scenarios/generic-pvc-full.yaml)
  - [generic-hpa-max-replicas.yaml](./scenarios/generic-hpa-max-replicas.yaml)

The generic scenario files are intended for supported app deployments in `online-boutique`. Override `target.name` at runtime to choose the deployment.
The generic files intentionally omit `target.name`; the client must supply it.
Some generic scenarios are still capability-gated:
- `generic-endpoints-not-ready.yaml` requires an HTTP readiness probe and a matching Service.
- `generic-pvc-full.yaml` requires a target container that mounts a PVC-backed volume.
- `generic-hpa-max-replicas.yaml` requires an HPA targeting the selected deployment.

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

The server will read Grafana credentials from environment variables if present, otherwise from [terraform.tfvars](./../terraform/terraform.tfvars).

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

Example generic run against `cartservice`:

```bash
cd /home/bjacklyn/ioss/k8s_outage_orchestrator
.venv/bin/python cli.py scenarios/generic-crashloop.yaml target.name=cartservice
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

`MANIFESTED` now means two things are true:

- the fault is visible in Kubernetes
- the matching Grafana alert is active in Alertmanager

`FAILED` is expected when no remediation agent is running. The important part is that cleanup still completes and the workload returns to baseline.

### 5. Verify the Alert in Grafana

Use the Grafana values from [terraform.tfvars](./../terraform/terraform.tfvars).

Check rule evaluation state:

```bash
curl -sS \
  -H "Authorization: Bearer <grafana_mcp_api_key>" \
  "https://<grafana-url>/api/prometheus/grafana/api/v1/rules"
```

This endpoint shows Grafana's current rule evaluation state and is useful for debugging evaluation timing.

Check active routed alerts:

```bash
curl -sS \
  -H "Authorization: Bearer <grafana_mcp_api_key>" \
  "https://<grafana-url>/api/alertmanager/grafana/api/v2/alerts"
```

This endpoint confirms the actual routed alert instance exists in Alertmanager and shows:

- `alertname`
- `startsAt`
- `endsAt`
- `receivers`
- labels and annotations attached to the alert

For operational validation, treat the Alertmanager API as the source of truth for whether the alert is currently active.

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
- The corresponding Grafana alert is no longer firing.

## Recommended Validation Checklist Per Scenario

For each scenario, record:

- Scenario file name
- Target deployment or resource
- Expected Grafana alert name
- Time fault was injected
- Time Grafana first showed the alert as firing
- Time Alertmanager first showed the alert as active
- Time backend received the webhook
- Time Alertmanager stopped showing the alert
- Time cleanup completed
- Any mismatches between Kubernetes manifestation and Grafana alert naming

## Notes and Caveats

- Event-based Grafana alerts can still lag behind raw Kubernetes recovery because alert lifecycle depends on both rule evaluation and Alertmanager state transitions.
- The rules API and Alertmanager API can briefly disagree during transitions. Use Alertmanager for "is this alert active right now?"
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
