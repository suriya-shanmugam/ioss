# DevOps Agent — Kubernetes Incident Resolver

Human-in-the-loop (HITL) prototype using **LangGraph** and **Google Gemini**. A Grafana-style alert triggers a planner, tool execution with approval gates for non-SAFE work, an **analyze/replan** step after each task, and a final incident report.

---

## Architecture

```
Grafana Alert (webhook)
        │
        ▼
┌──────────────────────────────────────────────────────────────┐
│  LangGraph agent                                             │
│                                                              │
│  1. load_context                                             │
│       • Mission: agent_mission.md                            │
│       • Always: config/ (Environment, Observability,        │
│         tools, criticality)                                  │
│       • Per incident: run_book/ (mapped by alertname)      │
│                                                              │
│  2. plan_tasks  ← Gemini proposes an ordered task list      │
│       • Effective criticality from config + rules engine     │
│                                                              │
│  3. execute_task  (one task)                                │
│       • SAFE      → run tool immediately                     │
│       • MEDIUM+   → HITL gate → approve / modify / reject    │
│                                                              │
│  4. analyze_task ← Gemini reviews results, may update tasks  │
│       └── loop to 3 until no remaining work                  │
│                                                              │
│  5. synthesize  ← Gemini writes the incident report          │
└──────────────────────────────────────────────────────────────┘
```

### IncidentBoard flow (optional)

Alternate graph: **ordered queue + append-only execution history**. After each tool, raw output stays on the board; the LLM only sees **insights** in history plus **last_executed** (with raw result) and the current queue. Use **`recall`** with `{"task_id": "<id>"}` to pull a past raw result on demand; use **`$ref:task_id`** in args to substitute stored results. Entrypoint: `python main_board.py` (same env as `main.py`). Implementation: `incident_board/`, `graph_builder_board.py`, `graph_board_nodes.py`.

**Context split**

| What | Where | When |
|------|--------|------|
| Agent mission (behavior) | `agent_mission.md` | Every run |
| Environment, observability, tool registry, criticality, MCP servers | `config/*.yaml` | Every run |
| Runbook steps for this alert type | `run_book/` + `run_book/index.yaml` | Selected by `alertname` |

**MCP tools** (optional): `config/mcp.yaml` defines MCP servers (**stdio** or **SSE**) and **per-tool criticality** under each server. Discovered tools are named `mcp:<server_id>:<mcp_tool_name>` and appear in the planner alongside built-in tools. Requires **Python 3.10+** and `pip install` of the `mcp` package. For remote Grafana (or similar), use `transport: sse` and `url: …/sse` — the same shape as LangChain’s `MultiServerMCPClient({ "grafana": { "transport": "sse", "url": "..." } })`. See `demo_mcp_server.py` for a minimal stdio server.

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
│   └── criticality.yaml    # Levels + dynamic rules (e.g. scale_deployment)
├── run_book/
│   ├── index.yaml          # Maps Grafana alertname → runbook file
│   ├── default.md          # Fallback runbook
│   └── …                   # One file per alert type (e.g. *.md)
├── demo_mcp_server.py      # Example stdio MCP server (Python 3.10+)
├── mcp_bridge.py           # MCP discovery + tool calls
├── context_loader.py       # Builds config + runbook + merged LLM context
├── runbook_resolver.py     # Resolves runbook path from alert
├── graph_builder.py        # LangGraph wiring
├── graph_nodes.py          # plan_tasks, execute, analyze, synthesize
├── prompts.py              # Planner / analyzer / report prompts
├── models.py               # AgentState, Task, ToolMeta
├── llm_factory.py        # Gemini client
├── tools.py                # Stub tool implementations + dispatch
├── hitl.py                 # Human approval (CLI; swap for Slack/PD)
├── main.py                 # Entry point — sample Grafana alert
├── requirements.txt
├── pytest.ini              # test paths for this package
├── tests/                  # Mocked graph scenarios (see README)
└── agent.py                # Legacy shim / re-exports (optional import)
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

### Graph flow tests (mocked LLM)

End-to-end scenarios **without** `GEMINI_API_KEY`: the suite mocks `make_llm`, and selectively mocks HITL / `dispatch_tool`. Requires **Python 3.10+** (same as MCP).

```bash
cd ioss-agent-workflow
python3.10 -m pytest tests/test_graph_flows.py -v
```

| Case | What is exercised |
|------|---------------------|
| 1 | Happy path: planned SAFE tasks execute and report succeeds |
| 2 | MEDIUM task rejected; analyzer replans; follow-up SAFE task completes |
| 3 | Tool returns error; analyzer adds recovery task; dispatch succeeds on retry |
| 4 | Tasks complete; final report explicitly marks incident **UNRESOLVED** |

---

## How HITL works

For tasks whose **effective** criticality is **MEDIUM**, **HIGH**, or **CRITICAL**, execution pauses until a human chooses:

- **[a] Approve** — run the tool with the proposed params  
- **[m] Modify** — paste JSON params, then run  
- **[r] Reject** — skip the task; results are still passed to **analyze_task**, which may replan or add follow-up work  

SAFE tools run without this gate.

Example (illustrative params):

```
Task ID:    t2
Tool:       restart_deployment
Params:     {"namespace": "app", "deployment_name": "api"}
```

---

## Criticality (config-driven)

Base levels and tool metadata come from **`config/tools.yaml`**. Meaning of levels and dynamic overrides (for example `scale_deployment` when `replicas == 0`) live in **`config/criticality.yaml`**. The runtime resolves **effective** criticality before planning/execution; the model cannot assign a lower severity than the rules allow for that tool call.

---

## Extending for production

| Area | What to change |
|------|----------------|
| Tools | `tools.py` — built-in stubs; wire real Kubernetes / observability clients |
| MCP | `config/mcp.yaml` + `mcp_bridge.py` — stdio servers; per-tool criticality under each server |
| HITL | `hitl.py` — Slack, PagerDuty, ticket workflow |
| Config | `config/*.yaml` — environments, registry, criticality rules |
| Runbooks | `run_book/` + `index.yaml` — new alert types |
| Ingest | `main.py` — real Grafana/Alertmanager webhook payload |
| Model | `llm_factory.py` — model name / provider |

---

## Adding a runbook for a new alert

1. Add a file under `run_book/`, e.g. `MyAlert.md`.  
2. In `run_book/index.yaml`, under `by_alertname`, set `MyAlertName: MyAlert.md`.  
3. Ensure incoming alerts include matching `alertname` (or `labels.alertname`).  
4. If no mapping matches, **`default.md`** is used.
