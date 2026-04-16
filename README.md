
# IOSS Monorepo

IOSS is an incident operations platform that ingests alerts, tracks incidents, runs automated remediation workflows, and exposes a frontend for operators.

This repository contains:
- application code (`ioss-frontend`, `ioss-backend`)
- autonomous remediation runtime (`ioss-agent`, `ioss-agent-workflow`)
- shared message contracts (`ioss-common`)
- validation tooling (`k8s_outage_orchestrator`)
- full infrastructure/deployment composition (`terraform`)

## Repository Structure

- [`ioss-frontend/`](ioss-frontend/) - React/Vite dashboard, Cognito auth, incident APIs, and SSE incident stream client.
- [`ioss-backend/`](ioss-backend/) - FastAPI API for alert ingestion, incidents, teams/on-call, queue orchestration, and event publishing.
- [`ioss-agent/`](ioss-agent/) - queue worker/runtime that processes incident steps and executes remediation workflows.
- [`ioss-agent-workflow/`](ioss-agent-workflow/) - LangGraph remediation workflow package used by `ioss-agent`.
- [`ioss-common/`](ioss-common/) - shared workflow/SQS models and utilities used across backend and agent.
- [`k8s_outage_orchestrator/`](k8s_outage_orchestrator/) - fault-injection and end-to-end validation harness for alert->incident->recovery flow.
- [`terraform/`](terraform/) - AWS + EKS + app + observability + MCP deployment wiring.

## System Communication

```mermaid
flowchart LR
  grafana["Grafana/Alertmanager"] -->|"Webhook /api/alerts"| backend["IOSS Backend (FastAPI)"]
  frontend["IOSS Frontend"] <-->|"REST + SSE (/api)"| backend
  backend -->|"SQS agent work"| agent["IOSS Agent Worker"]
  agent -->|"SQS agent results"| backend
  agent -->|"MCP over SSE"| grafanaMcp["Grafana MCP"]
  agent -->|"MCP over SSE"| k8sMcp["Kubernetes MCP"]
  orchestrator["k8s_outage_orchestrator"] -->|"Inject workload faults"| workload["online-boutique workloads"]
  workload -->|"Triggers alerts"| grafana
```

## Runtime/Data Flow

1. `k8s_outage_orchestrator` (or real workload failures) produces conditions that trigger Grafana alerts.
2. Grafana/Alertmanager sends webhooks to backend at `/api/alerts`.
3. Backend persists incident/workflow state (DynamoDB), then enqueues agent work (SQS).
4. `ioss-agent` consumes work, runs investigation/remediation via `ioss-agent-workflow`, and uses Grafana/Kubernetes MCP servers for tools.
5. Agent publishes step results back to SQS; backend workers consume and update incident state.
6. Backend streams incident updates through Redis-backed SSE; frontend renders current incident status and details.

## Infrastructure Composition

Terraform is the source of truth for deployment topology:
- Provisions VPC + EKS + IAM + ECR.
- Deploys backend, frontend, Redis, and backend workers.
- Configures ingress routing:
  - `/api` -> backend service
  - `/` -> frontend service
- Exposes webhook URL as `https://<host>/api/alerts`.
- Provisions SQS queues for backend->agent work and agent->backend results.
- Deploys Grafana MCP and Kubernetes MCP services used by the agent.

Start here:
- [`terraform/main.tf`](terraform/main.tf)
- [`terraform/modules/ioss/main.tf`](terraform/modules/ioss/main.tf)
- [`terraform/modules/ioss/outputs.tf`](terraform/modules/ioss/outputs.tf)

## Quickstart Pointers

Use subproject READMEs for full setup instructions:
- Backend local/dev: [`ioss-backend/README.md`](ioss-backend/README.md)
- Frontend local/dev: [`ioss-frontend/README.md`](ioss-frontend/README.md)
- Agent runtime: [`ioss-agent/README.md`](ioss-agent/README.md)
- Workflow package: [`ioss-agent-workflow/README.md`](ioss-agent-workflow/README.md)
- Validation harness: [`k8s_outage_orchestrator/README.md`](k8s_outage_orchestrator/README.md)

## Naming Notes

- Some variables use historical names such as `GRAFANA_MCP_URL` while also being used for Grafana API access in parts of backend/terraform wiring. Treat variable names as implementation details and rely on module docs/outputs for effective endpoints.
