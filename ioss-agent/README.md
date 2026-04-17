# IOSS Backend Agent

**Intelligent Observability Stack System** - An LLM-powered agent system that automatically analyzes application issues using Grafana's MCP (Model Context Protocol) server.

## 🏗️ Architecture

```
┌─────────────────────────────────────────────────────────────────────────────┐
│                              IOSS Backend Agent                              │
├─────────────────────────────────────────────────────────────────────────────┤
│                                                                              │
│   ┌─────────────┐     ┌─────────────────────────────────────────────────┐   │
│   │   Alert     │     │              LangGraph Workflow                  │   │
│   │  Webhook    │────►│  ┌──────────────┐                               │   │
│   │  (Any JSON) │     │  │  Supervisor  │◄──────────────────────┐       │   │
│   └─────────────┘     │  └──────┬───────┘                       │       │   │
│                       │         │                                │       │   │
│                       │    ┌────┴────┐                          │       │   │
│                       │    ▼         ▼                          │       │   │
│                       │ ┌─────────┐ ┌─────────────┐             │       │   │
│                       │ │LogAgent │ │MetricsAgent │             │       │   │
│                       │ │ (Loki)  │ │(Prometheus) │─────────────┘       │   │
│                       │ └────┬────┘ └──────┬──────┘                     │   │
│                       └──────┼─────────────┼────────────────────────────┘   │
│                              │             │                                 │
│                              ▼             ▼                                 │
│                       ┌─────────────────────────────┐                       │
│                       │     Grafana MCP Server      │                       │
│                       │  • query_loki_logs          │                       │
│                       │  • query_prometheus         │                       │
│                       └─────────────┬───────────────┘                       │
│                                     │                                        │
└─────────────────────────────────────┼────────────────────────────────────────┘
                                      │
                    ┌─────────────────┼─────────────────┐
                    ▼                 ▼                 ▼
              ┌──────────┐     ┌──────────┐     ┌──────────┐
              │   Loki   │     │Prometheus│     │  Jaeger  │
              │  (Logs)  │     │(Metrics) │     │ (Traces) │
              └──────────┘     └──────────┘     └──────────┘
```

## 📁 Project Structure

```
ioss-backend-agent/
├── agent-backend/              # Main agent application
│   ├── app.py                  # CLI & API server entry point
│   ├── api.py                  # FastAPI webhook endpoints
│   ├── agents.py               # LangGraph ReAct agent definitions
│   ├── nodes.py                # Graph node implementations
│   ├── graph.py                # LangGraph workflow construction
│   ├── config.py               # Environment-based configuration
│   ├── models.py               # Pydantic data models
│   ├── alert_handler.py        # Flexible alert parsing & label mapping
│   ├── logger.py               # Colored logging configuration
│   └── requirements.txt        # Python dependencies
│
├── demo-services/              # Demo microservices for testing
│   ├── university-portal/      # Frontend service (calls payment-service)
│   ├── payment-service/        # Backend service (throws DB errors)
│   ├── k8s-deployment.yaml     # Kubernetes deployment
│   └── README.md               # Demo setup instructions
│
├── mcp_server/                 # Grafana MCP server configuration
│   ├── mcp-grafana.yaml        # Kubernetes deployment
│   └── README.md               # Setup instructions
│
├── otel_collector/             # OpenTelemetry Collector setup
│   ├── otel-collector-values.yaml  # Helm values
│   ├── otel-collector-rbac.yaml    # RBAC configuration
│   └── README.md               # Setup instructions
│
└── sample-app/                 # Simple test application
    ├── app.py                  # Flask app with OTel instrumentation
    └── deployment.yaml         # Kubernetes deployment
```

## 🚀 Quick Start

### Prerequisites

- Python 3.10+
- Kubernetes cluster (Minikube recommended)
- Grafana with Loki & Prometheus datasources
- Grafana MCP Server deployed
- Google API Key (for Gemini models)

### 1. Set Environment Variables

```bash
export GRAFANA_MCP_URL='http://192.168.49.2:30080/sse'
export LOKI_DATASOURCE_UID='your-loki-datasource-uid'
export PROMETHEUS_DATASOURCE_UID='your-prometheus-datasource-uid'
export GOOGLE_API_KEY='your-google-api-key'
export AGENT_RUNTIME_CONFIG_PATH='/etc/ioss-agent/agent-runtime-config.yaml'

# Optional
export LOG_SERVICE_NAME='payment-service'
```

### 2. Install Dependencies

```bash
cd agent-backend
pip install -r requirements.txt
```

### 3. Run the Agent

**CLI Mode:**
```bash
# Default query
python app.py

# Custom query
python app.py "Find errors in payment-service"

# Analyze alert from file
python app.py --alert alert.json

# With debug logging
python app.py --debug "Find errors"
```

**API Server Mode:**
```bash
python app.py --serve --port 8000
```

## 📡 API Endpoints

| Endpoint | Method | Description |
|----------|--------|-------------|
| `/` | GET | Health check |
| `/health` | GET | Detailed health with config |
| `/graph` | GET | Workflow visualization |
| `/analyze` | POST | Run query analysis |
| `/webhook` | POST | Async alert processing |
| `/webhook/sync` | POST | Sync alert processing (returns full results) |
| `/analysis/{id}` | GET | Get background analysis result |

## 📨 Webhook Format

The agent accepts **any JSON format** and extracts relevant labels automatically.

### Alertmanager Format (Recommended)

```bash
curl -X POST http://localhost:8000/webhook/sync \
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
          "app": "payment-service"
        },
        "annotations": {
          "summary": "High error rate in payment-service",
          "description": "Payment service experiencing database connection failures"
        },
        "startsAt": "2025-12-04T22:00:00Z"
      }
    ]
  }'
```

### Simple Format

```bash
curl -X POST http://localhost:8000/webhook/sync \
  -H "Content-Type: application/json" \
  -d '{
    "alertname": "DatabaseError",
    "service": "payment-service",
    "namespace": "default",
    "description": "Database connection failures detected"
  }'
```

## 📤 Response Format

```json
{
    "insights": [
        {
            "type": "log",
            "key": "Database Connection Errors Detected",
            "value": "Found 8 ERROR logs showing DatabaseConnectionError",
            "result": "<raw Loki query results>",
            "description": "Analysis shows repeated database connection failures..."
        },
        {
            "type": "metric",
            "key": "System Resources Normal",
            "value": "Pod running healthy (CPU: 45%, Memory: 60%)",
            "result": "<raw Prometheus query results>",
            "description": "Metrics analysis shows normal resource utilization..."
        }
    ],
    "resolution_summary": "The payment-service is experiencing database connection pool exhaustion. Root cause: max_connections limit reached. Recommendation: Increase connection pool size.",
    "updated_at": "2025-12-04T22:45:09Z"
}
```

## 🏷️ Label Mapping

The agent automatically maps alert labels to Loki query labels:

| Alert Label | Loki Label |
|-------------|------------|
| `app` | `service_name` |
| `service` | `service_name` |
| `namespace` | `k8s_namespace_name` |
| `pod` | `k8s_pod_name` |
| `node` | `k8s_node_name` |
| `deployment` | `k8s_deployment_name` |

## 🤖 Agent System

### Supervisor Agent
- Routes tasks to specialized agents
- Synthesizes findings from LogAgent and MetricsAgent
- Provides final resolution summary with root cause and recommendations

### LogAgent
- Queries Grafana Loki for application logs
- Identifies error patterns, stack traces, and exceptions
- Outputs structured analysis: KEY, VALUE, DESCRIPTION

### MetricsAgent
- Queries Grafana Prometheus for metrics
- Checks CPU, memory, pod health, restarts
- Outputs structured analysis: KEY, VALUE, DESCRIPTION

## 🧪 Demo Services

The `demo-services/` directory contains two microservices for testing:

- **university-portal**: Frontend that calls payment-service
- **payment-service**: Backend that intentionally throws database errors (70% error rate)

### Deploy Demo Services

```bash
# Build images (Minikube)
eval $(minikube docker-env)
cd demo-services
docker build -f payment-service/Dockerfile -t payment-service:latest .
docker build -f university-portal/Dockerfile -t university-portal:latest .

# Deploy
kubectl apply -f k8s-deployment.yaml

# Generate errors
PORTAL_URL=$(minikube service university-portal --url)
curl "$PORTAL_URL/simulate-traffic?count=20"
```

## 🔧 Configuration

| Environment Variable | Required | Default | Description |
|---------------------|----------|---------|-------------|
| `GRAFANA_MCP_URL` | Yes | - | MCP server SSE endpoint |
| `KUBERNETES_MCP_URL` | Yes | - | Kubernetes MCP server SSE endpoint |
| `LOKI_DATASOURCE_UID` | Yes | - | Grafana Loki datasource UID |
| `PROMETHEUS_DATASOURCE_UID` | Yes | - | Grafana Prometheus datasource UID |
| `GOOGLE_API_KEY` | Yes | - | Google API key for Gemini |
| `AGENT_RUNTIME_CONFIG_PATH` | Yes | - | Mounted YAML file with per-role model and recursion settings |
| `LOG_SERVICE_NAME` | No | `python-log-service` | Default service name |
| `LOG_QUERY_LIMIT` | No | `5` | Default log query limit |
| `LOG_LEVEL` | No | `INFO` | Logging level |

In deployed environments, Terraform renders the runtime YAML referenced by `AGENT_RUNTIME_CONFIG_PATH` from `ioss_agent_runtime_config`. Per-role settings such as `model`, `max_retries`, and `recursion_limit` should be changed in Terraform rather than by editing the in-container file.

## 📊 OpenTelemetry Setup

The project includes OpenTelemetry Collector configuration for collecting logs and traces:

```bash
# Apply RBAC
kubectl apply -f otel_collector/otel-collector-rbac.yaml

# Install via Helm
helm upgrade --install otel-collector open-telemetry/opentelemetry-collector \
  --namespace default \
  -f otel_collector/otel-collector-values.yaml
```

## 🔍 Debugging

Enable debug logging to see detailed agent flow:

```bash
# CLI
python app.py --debug "Find errors"

# API
LOG_LEVEL=DEBUG python app.py --serve
```

Log output includes:
- Supervisor routing decisions
- Agent tool calls and arguments
- Tool results (Loki/Prometheus responses)
- Final agent analysis

## 📝 License

MIT

## 🤝 Contributing

1. Fork the repository
2. Create a feature branch
3. Make your changes
4. Submit a pull request
