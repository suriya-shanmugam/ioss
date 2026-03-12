# IOSS Backend - Incident Response System

A **FastAPI** backend application for automated incident management. It ingests alerts from **Grafana** via webhooks, stores them in **DynamoDB**, and calls an external **Agent Service** for AI-powered analysis and resolution.

## 🏗️ Architecture

```
┌─────────────┐     POST /alerts/     ┌──────────────────┐
│   Grafana   │ ──────────────────▶   │   IOSS Backend   │
│  (Webhooks) │                       │   (Port 8000)    │
└─────────────┘                       └────────┬─────────┘
                                               │
                                 1. Create incident (inprogress)
                                 2. Return 202 immediately
                                               │
                                      Background Task
                                               │
                                               ▼
                                 ┌─────────────────────────┐
                                 │   POST /webhook/sync    │
                                 │   Agent Service (:8001) │
                                 └───────────┬─────────────┘
                                             │
                                             ▼
                                 ┌─────────────────────────┐
                                 │      DynamoDB           │
                                 │   (Incidents Table)     │
                                 └─────────────────────────┘
```

---

## 🚀 Quick Start

### Option 1: Docker Compose (Recommended)

```bash
# Start all services (LocalStack + Backend)
docker-compose up --build

# Or run in background
docker-compose up -d --build
```

This starts:
- **LocalStack** (DynamoDB) on port `4566`
- **IOSS Backend** on port `8000`
- **Init container** to create DynamoDB table

### Option 2: Local Development

```bash
# 1. Create virtual environment
python -m venv env
source env/bin/activate  # Linux/Mac
# or: env\Scripts\activate  # Windows

# 2. Install dependencies
pip install -r requirements.txt

# 3. Copy and configure environment
cp env.example .env
# Edit .env with your settings

# 4. Create DynamoDB table
python create_table.py

# 5. Run the application
python run.py
```

---

## ⚙️ Configuration

All configuration is via environment variables. See `env.example` for full list.

### Key Environment Variables

| Variable | Default | Description |
|----------|---------|-------------|
| `AWS_REGION` | `us-east-1` | AWS region for DynamoDB |
| `DYNAMODB_TABLE_NAME` | `Incidents` | DynamoDB table name |
| `DYNAMODB_ENDPOINT_URL` | (empty) | LocalStack endpoint for local dev |
| `AWS_ACCESS_KEY_ID` | (empty) | AWS credentials (use IAM in prod) |
| `AWS_SECRET_ACCESS_KEY` | (empty) | AWS credentials (use IAM in prod) |
| `HOST` | `0.0.0.0` | Server bind address |
| `PORT` | `8000` | Server port |
| `ROOT_PATH` | (empty) | API prefix for ingress (e.g., `/api`) |
| `CORS_ORIGINS` | `localhost:5173,3000` | Comma-separated allowed origins |
| `AGENT_SERVICE_URL` | `http://localhost:8001` | Agent service base URL |
| `AGENT_SERVICE_TIMEOUT` | `60` | Timeout for agent calls (seconds) |

---

## 📂 Project Structure

```
ioss_backend/
├── app/
│   ├── main.py                 # FastAPI app initialization
│   ├── config.py               # Environment variables handling
│   ├── db/
│   │   └── dynamo.py           # DynamoDB connection
│   ├── models/
│   │   └── schemas.py          # Pydantic models
│   ├── routers/
│   │   └── alerts.py           # API endpoints
│   └── services/
│       ├── incident_service.py # DynamoDB CRUD operations
│       └── analysis_service.py # Agent service integration
├── create_table.py             # DynamoDB table provisioning
├── run.py                      # Application entry point
├── Dockerfile                  # Multi-stage Docker build
├── docker-compose.yml          # Local dev with LocalStack
├── requirements.txt            # Python dependencies
└── env.example                 # Environment template
```

---

## 🔌 API Endpoints

| Method | Endpoint | Description |
|--------|----------|-------------|
| `GET` | `/` | Health check |
| `POST` | `/alerts/` | Receive Grafana webhook |
| `GET` | `/alerts/` | List incidents (paginated) |
| `GET` | `/alerts/{incident_id}` | Get incident details |

### Swagger UI

Access interactive API docs at: `http://localhost:8000/docs`

---

## 🤖 Agent Service Integration

The backend calls an external Agent Service for AI-powered analysis of incidents.

### Request

```
POST {AGENT_SERVICE_URL}/webhook/sync
Content-Type: application/json

{
  "receiver": "webhook",
  "status": "firing",
  "alerts": [...],
  "groupKey": "..."
}
```

### Expected Response

```json
{
  "insights": [
    {
      "type": "log",
      "key": "Database Connection Errors Detected",
      "value": "Found 8 ERROR logs showing repeated DatabaseConnectionError",
      "result": "<raw Loki tool output>",
      "description": "Analysis of payment-service logs reveals repeated database connection failures..."
    },
    {
      "type": "metric",
      "key": "System Resources Normal",
      "value": "Pod running with healthy resource utilization (CPU: 45%, Memory: 60%)",
      "result": "<raw Prometheus tool output>",
      "description": "Metrics analysis for payment-service shows: Pod Status: Running..."
    }
  ],
  "actions": [],
  "resolution_summary": "The payment-service is experiencing database connection pool exhaustion...",
  "updated_at": "2025-12-04T22:45:09Z"
}
```

### Incident Status Values

| Status | Description |
|--------|-------------|
| `inprogress` | Incident created, waiting for agent analysis |
| `resolved` | Agent returned actions or resolution |
| `analyzed` | Agent analyzed but no actions taken |
| `error` | Agent call failed (timeout/HTTP error) |

---

## 💾 DynamoDB Schema

### Table: `Incidents`

| Attribute | Type | Key | Description |
|-----------|------|-----|-------------|
| `incident_id` | String | **Partition Key** | Unique ID (e.g., `inc-a1b2c3d4`) |
| `status` | String | **GSI PK** | Incident status |
| `created_at` | String | **GSI SK** | ISO timestamp for sorting |

### Global Secondary Index: `StatusIndex`

Enables querying by status with sorting by `created_at` (newest first).

### Document Structure

```json
{
  "incident_id": "inc-a1b2c3d4",
  "status": "resolved",
  "created_at": "2023-11-25T14:30:00Z",
  "updated_at": "2023-11-25T14:32:00Z",
  "alert_name": "HighCpuUsage",
  "severity": "critical",
  "grafana_metadata": {
    "fingerprint": "a1b2c3d4e5f6g7h8",
    "labels": { ... },
    "annotations": { ... }
  },
  "insights": [
    {
      "type": "metric",
      "key": "cpu_usage",
      "value": "94%",
      "result": "<raw tool output>",
      "description": "CPU spike correlated with batch-job start time."
    }
  ],
  "actions": [
    {
      "command": "kubectl top pod payment-service",
      "explanation": "Verifying current resource consumption.",
      "result": "CPU: 1900m (Limit: 2000m)"
    }
  ],
  "resolution_summary": "Restarted pod to clear stuck thread. CPU normalized."
}
```

---

## 🧪 Testing

### Test Grafana Webhook

```bash
curl -X POST http://localhost:8000/alerts/ \
  -H "Content-Type: application/json" \
  -d '{
    "receiver": "webhook",
    "status": "firing",
    "alerts": [
      {
        "status": "firing",
        "labels": {
          "alertname": "HighMemoryUsage",
          "severity": "critical",
          "namespace": "production",
          "pod": "payment-service-abc123"
        },
        "annotations": {
          "summary": "Memory > 90%",
          "description": "Pod is approaching OOM"
        },
        "startsAt": "2023-11-20T10:00:00Z",
        "fingerprint": "a1b2c3d4"
      }
    ],
    "groupKey": "test-group"
  }'
```

### List Incidents

```bash
# All incidents
curl http://localhost:8000/alerts/

# Filter by status
curl "http://localhost:8000/alerts/?status=inprogress&limit=10"
```

### Get Incident Details

```bash
curl http://localhost:8000/alerts/inc-a1b2c3d4
```

---

## 🐳 Docker

### Build Image

```bash
docker build -t ioss-backend .
```

### Run Container

```bash
docker run -p 8000:8000 \
  -e AWS_REGION=us-east-1 \
  -e DYNAMODB_ENDPOINT_URL=http://host.docker.internal:4566 \
  -e AGENT_SERVICE_URL=http://host.docker.internal:8001 \
  ioss-backend
```

---

## 📝 License

MIT
