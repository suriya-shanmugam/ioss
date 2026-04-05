# DevOps Agent — Kubernetes Incident Resolver

Human-in-the-loop (HITL) prototype using **LangGraph** and **Google Gemini**. A Grafana-style alert triggers an **IncidentBoard** agent: an ordered task queue, append-only execution history, **insight compression** after each tool (raw results stay on the board; the LLM sees insights in history plus **last_executed**), optional **`recall`** / **`$ref:task_id`** for selective memory, and a final incident report.

---

## Architecture

```
Grafana Alert (webhook)
        │
        ▼
┌──────────────────────────────────────────────────────────────┐
│  LangGraph agent (IncidentBoard)                             │
│                                                              │
│  1. load_context                                             │
│       • Mission: agent_mission.md                            │
│       • Always: config/ (Environment, Observability,        │
│         tools, criticality)                                  │
│       • Per incident: run_book/ (mapped by alertname)        │
│                                                              │
│  2. board_seed_plan ← Gemini proposes initial queue (JSON)    │
│       • Effective criticality from config + rules engine     │
│                                                              │
│  3. board_execute_step (one task)                            │
│       • SAFE      → run tool (or built-in recall)            │
│       • MEDIUM+   → HITL gate → approve / modify / reject    │
│                                                              │
│  4. board_replan ← Gemini writes insight + full new queue     │
│       └── loop to 3 until resolved or limits / stuck         │
│                                                              │
│  5. board_synthesize_report ← Gemini writes incident report  │
└──────────────────────────────────────────────────────────────┘
```

Details: `incident_board/`, `incident_board_instructions.md`, `graph_board_nodes.py`.

**Context split**

| What | Where | When |
|------|--------|------|
| Agent mission (behavior) | `agent_mission.md` | Every run |
| Environment, observability, tool registry, criticality, MCP servers | `config/*.yaml` | Every run |
| Runbook steps for this alert type | `run_book/` + `run_book/index.yaml` | Selected by `alertname` |

**MCP tools** (optional): `config/mcp.yaml` defines MCP servers (**stdio** or **SSE**) and **per-tool criticality** under each server. Discovered tools are named `mcp:<server_id>:<mcp_tool_name>` and appear in seed/replan prompts alongside built-in tools. Requires **Python 3.10+** and `pip install` of the `mcp` package. For remote Grafana (or similar), use `transport: sse` and `url: …/sse` — the same shape as LangChain’s `MultiServerMCPClient({ "grafana": { "transport": "sse", "url": "..." } })`. See `demo_mcp_server.py` for a minimal stdio server.

---

## Repository layout

```
.
├── agent_mission.md        # Mission / steering only (tools/criticality live in config/)
├── config/
│   ├── Environment.yaml    # Cluster / topology (example)
│   ├── Observability.yaml  # Logs, metrics, traces
│   ├── tools.yaml          # Built-in tool registry (names ↔ base criticality)
│   ├── mcp.yaml            # MCP stdio servers + per-tool criticality
│   └── criticality.yaml    # Level definitions (per-tool levels live in tools.yaml / mcp.yaml)
├── run_book/
│   ├── index.yaml          # Maps Grafana alertname → runbook file
│   ├── default.md          # Fallback runbook
│   └── …                   # One file per alert type (e.g. *.md)
├── demo_mcp_server.py      # Example stdio MCP server (Python 3.10+)
├── mcp_bridge.py           # MCP discovery + tool calls
├── context_loader.py       # Builds config + runbook + merged LLM context
├── runbook_resolver.py     # Resolves runbook path from alert
├── graph_builder.py        # LangGraph wiring (IncidentBoard)
├── graph_board_nodes.py    # Re-exports graph_board (stable import path)
├── graph_board/            # nodes, prompts, criticality, task execution, reporting
├── incident_board/         # board model, prompts, parse_llm_response
├── prompts.py              # Final report prompt
├── models.py               # AgentState (board), ToolMeta
├── llm_factory.py        # Gemini client
├── tools.py                # Stub tool implementations + dispatch
├── hitl.py                 # Human approval (CLI; swap for Slack/PD)
├── main.py                 # Entry point — sample Grafana alert
├── requirements.txt
├── pytest.ini              # test paths for this package
├── tests/                  # Mocked graph scenarios (see README)
└── agent.py                # Optional: `build_graph`, `AgentState`
```

---

## Setup

```bash
pip install -r requirements.txt
export GEMINI_API_KEY=your_key_here   # or GOOGLE_API_KEY
python main.py
```

Non-interactive smoke (auto-approve HITL prompts):

```bash
echo -e "a\na\na" | python main.py
```

### Tests (mocked LLM)

Run **without** `GEMINI_API_KEY`: mocks `graph_board_nodes.make_llm`, HITL, etc. Requires **Python 3.10+** (same as MCP).

```bash
cd ioss-agent-workflow
python3.10 -m pytest tests/ -v
```

`tests/test_incident_board.py` covers board primitives and a one-step mocked graph run.

---

## How HITL works

For tasks whose **effective** criticality is **MEDIUM**, **HIGH**, or **CRITICAL**, execution pauses until a human chooses:

- **[a] Approve** — run the tool with the proposed params  
- **[m] Modify** — paste JSON params, then run  
- **[r] Reject** — skip the task; the next **board_replan** turn sees the skip result as **last_executed** and can enqueue follow-up work  

SAFE tools run without this gate.

Example (illustrative params):

```
Task ID:    t2
Tool:       restart_deployment
Params:     {"namespace": "app", "deployment_name": "api"}
```

---

## Criticality (config-driven)

Each tool’s **criticality** is set in **`config/tools.yaml`** (built-ins) and **`config/mcp.yaml`** (MCP tools). **`config/criticality.yaml`** documents what SAFE / MEDIUM / HIGH / CRITICAL mean for HITL. The runtime looks up the tool name in the merged registry before each step; **unknown tools default to SAFE**. The planner model does not choose criticality.

---

## Extending for production

| Area | What to change |
|------|----------------|
| Tools | `tools.py` — built-in stubs; wire real Kubernetes / observability clients |
| MCP | `config/mcp.yaml` + `mcp_bridge.py` — stdio servers; per-tool criticality under each server |
| HITL | `hitl.py` — Slack, PagerDuty, ticket workflow |
| Config | `config/*.yaml` — environments, tool registry, per-tool criticality |
| Runbooks | `run_book/` + `index.yaml` — new alert types |
| Ingest | `main.py` — real Grafana/Alertmanager webhook payload |
| Model | `llm_factory.py` — model name / provider |

---

## Adding a runbook for a new alert

1. Add a file under `run_book/`, e.g. `MyAlert.md`.  
2. In `run_book/index.yaml`, under `by_alertname`, set `MyAlertName: MyAlert.md`.  
3. Ensure incoming alerts include matching `alertname` (or `labels.alertname`).  
4. If no mapping matches, **`default.md`** is used.
