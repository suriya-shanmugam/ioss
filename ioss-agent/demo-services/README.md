# Demo Services - University Portal & Payment Service

This demo creates a scenario where `payment-service` throws database errors, causing failures in `university-portal`. The IOSS agent can then analyze these errors.

## Architecture

```
┌─────────────────────┐         ┌─────────────────────┐
│  university-portal  │ ──────► │   payment-service   │
│    (Frontend)       │         │    (Backend)        │
│                     │         │                     │
│  Logs: INFO, ERROR  │         │  Logs: ERROR        │
│  when payment fails │         │  - DatabaseError    │
│                     │         │  - ConnectionPool   │
│                     │         │  - Timeout          │
└─────────────────────┘         └─────────────────────┘
         │                               │
         └───────────────┬───────────────┘
                         │
                         ▼
              ┌─────────────────────┐
              │   OTel Collector    │
              │   → Loki (logs)     │
              │   → Jaeger (traces) │
              └─────────────────────┘
```

## Quick Start

### 1. Build Docker Images (Minikube)

```bash
# Point to Minikube's Docker daemon
eval $(minikube docker-env)

# Build images
cd /home/suriya/repo/ioss-backend-agent/demo-services

docker build -f payment-service/Dockerfile -t payment-service:latest .
docker build -f university-portal/Dockerfile -t university-portal:latest .
```

### 2. Deploy to Kubernetes

```bash
kubectl apply -f k8s-deployment.yaml
```

### 3. Verify Deployment

```bash
kubectl get pods -l app=payment-service
kubectl get pods -l app=university-portal
```

### 4. Generate Errors (Trigger the Scenario)

```bash
# Get the university-portal URL
PORTAL_URL=$(minikube service university-portal --url)

# Trigger multiple payment requests (70% will fail)
curl "$PORTAL_URL/simulate-traffic?count=20"

# Or manually trigger a payment
curl "$PORTAL_URL/pay-tuition?student_id=STU001&amount=5000"
```

### 5. Check Logs in Grafana

Query in Grafana Loki:
```logql
{service_name=~"university-portal|payment-service", level="ERROR"}
```

## Calling the IOSS Agent

### Start the Agent API Server

```bash
cd /home/suriya/repo/ioss-backend-agent/agent-backend

# Set environment variables
export GRAFANA_MCP_URL='http://192.168.49.2:30080/sse'
export LOKI_DATASOURCE_UID='ef3dizthbw4xsf'
export PROMETHEUS_DATASOURCE_UID='df3dkkjd3cfeod'
export GOOGLE_API_KEY='your-api-key'

# Start the API server
python app.py --serve --port 8000
```

### Send Alert to Agent (Grafana Alert Format)

```bash
# Alert for payment-service errors
curl -X POST http://localhost:8000/webhook \
  -H "Content-Type: application/json" \
  -d '{
    "receiver": "ioss-agent",
    "status": "firing",
    "alerts": [
      {
        "status": "firing",
        "labels": {
          "alertname": "HighErrorRate",
          "severity": "critical",
          "service": "payment-service",
          "namespace": "default",
          "app": "payment-service",
          "team": "backend",
          "environment": "demo"
        },
        "annotations": {
          "summary": "High error rate in payment-service",
          "description": "Payment service is experiencing database connection failures. Error rate above 50% for the last 5 minutes.",
          "runbook": "https://wiki.internal/runbooks/payment-service-errors"
        },
        "startsAt": "'$(date -u +%Y-%m-%dT%H:%M:%SZ)'",
        "fingerprint": "payment-db-errors-001"
      }
    ],
    "groupLabels": {
      "alertname": "HighErrorRate"
    },
    "commonLabels": {
      "service": "payment-service"
    }
  }'

# Alert for university-portal errors
curl -X POST http://localhost:8000/webhook \
  -H "Content-Type: application/json" \
  -d '{
    "receiver": "ioss-agent",
    "status": "firing",
    "alerts": [
      {
        "status": "firing",
        "labels": {
          "alertname": "DownstreamServiceFailure",
          "severity": "high",
          "service": "university-portal",
          "namespace": "default",
          "app": "university-portal",
          "team": "frontend",
          "environment": "demo"
        },
        "annotations": {
          "summary": "University portal experiencing downstream failures",
          "description": "University portal is unable to process tuition payments due to payment-service failures.",
          "runbook": "https://wiki.internal/runbooks/portal-downstream-errors"
        },
        "startsAt": "'$(date -u +%Y-%m-%dT%H:%M:%SZ)'",
        "fingerprint": "portal-downstream-001"
      }
    ]
  }'
```

### Synchronous Analysis (Wait for Results)

```bash
curl -X POST http://localhost:8000/webhook/sync \
  -H "Content-Type: application/json" \
  -d '{
    "status": "firing",
    "alerts": [{
      "status": "firing",
      "labels": {
        "alertname": "PaymentServiceDatabaseError",
        "severity": "critical",
        "service": "payment-service",
        "namespace": "default"
      },
      "annotations": {
        "description": "Database connection errors in payment service causing tuition payment failures"
      }
    }]
  }'
```

### Simple Query Analysis

```bash
curl -X POST http://localhost:8000/analyze \
  -H "Content-Type: application/json" \
  -d '{
    "query": "Find all errors in payment-service and university-portal in the last hour. What is the root cause?"
  }'
```

## Expected Agent Analysis

The agent should:

1. **Query Loki** for errors in `payment-service`:
   - Find `DatabaseConnectionError`, `ConnectionPoolExhausted`, `QueryTimeoutError`
   - Identify the pattern of database failures

2. **Query Loki** for errors in `university-portal`:
   - Find downstream errors from payment-service calls
   - Correlate with payment-service failures

3. **Query Prometheus** for metrics:
   - Check pod health
   - Check resource usage

4. **Provide Root Cause Analysis**:
   - Payment service database connection issues
   - Connection pool exhaustion
   - Impact on university portal

## Adjusting Error Rate

You can change the error rate in the deployment:

```yaml
env:
- name: ERROR_RATE
  value: "0.9"  # 90% errors
- name: DB_CONNECTION_FAIL
  value: "true"
```

Then redeploy:
```bash
kubectl apply -f k8s-deployment.yaml
kubectl rollout restart deployment payment-service
```

