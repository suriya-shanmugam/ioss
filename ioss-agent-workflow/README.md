# DevOps Agent — Kubernetes Incident Resolver

Remediation-only workflow using **LangGraph** and **Google Gemini**. A diagnosis handoff triggers a remediation session: an **ExecutionLedger** (append-only runs with `unique_id`, raw `result`, and `insight`), an explicit **NextInvocation** `{tool, args}` for the next run, and an **execution_complete** flag. Full raw results are not repeated every turn; only **ledger summaries** (`unique_id` + `insight`) plus **last_execution** are carried forward. Use reserved tool **`ledger_fetch`** with `{ "unique_id": "..." }` to pull a stored raw result when needed.

---

## Architecture

```
Grafana Alert (webhook)
        │
        ▼
┌──────────────────────────────────────────────────────────────┐
│  LangGraph agent (remediation session)                       │
│                                                              │
│  1. load_context — mission, config/, run_book/               │
│                                                              │
│  2. run_planner — Gemini returns JSON:                       │
│       • insight_for_last_step (if last_execution present)    │
│       • remediation_plan (whiteboard; context only)          │
│       • next_invocation { tool, args } | null                │
│       • execution_complete                                   │
│                                                              │
│  3. route — synthesize if done / stuck / no next; else       │
│                                                              │
│  4. execute_invocation — assign unique_id,                    │
│       dispatch_tool or ledger_fetch; append ExecutionLedger  │
│       └── edge back to run_planner                           │
│                                                              │
│  5. synthesize_report — final incident report                │
└──────────────────────────────────────────────────────────────┘
```

**Packages:** `investigation/` (models, `ExecutionLedger`, prompts, `parse_planner_turn`), `graph_investigation/` (nodes, executor, reporting). Legacy design notes: `incident_board_instructions.md` (historical).

**Context split**

| What | Where | When |
|------|--------|------|
| Agent mission (behavior) | `agent_mission.md` | Every run |
| Environment, observability, tool registry, criticality, MCP servers | `config/*.yaml` | Every run |
| Runbook steps for this alert type | `run_book/` + `run_book/index.yaml` | Selected by `alertname` |

**MCP tools**: `config/mcp.yaml` — tools named `mcp:<server_id>:<mcp_tool_name>`. Requires **Python 3.10+** and the `mcp` package.

---

## Repository layout

```
.
├── agent_mission.md
├── config/
├── run_book/
├── investigation/             # ExecutionLedger / planner parse & prompts
├── graph_investigation/       # LangGraph nodes, executor, report builder
├── graph_builder.py           # load_context → run_planner ⇄ execute_invocation → synthesize
├── context_loader.py
├── models.py                  # AgentState, ToolMeta
├── tools.py
├── main.py
├── prompts.py                 # Final report template
├── tests/
│   ├── test_investigation_ledger.py
│   ├── test_investigation_parse.py
│   └── test_investigation_graph.py
└── agent.py
```

---

## Setup

```bash
pip install -r requirements.txt
export GEMINI_API_KEY=your_key_here   # or GOOGLE_API_KEY
python main.py
```

### Tests (mocked LLM)

```bash
cd ioss-agent-workflow
python3.10 -m pytest tests/ -v
```

Patch targets for mocks: `graph_investigation.nodes.make_llm`, `graph_investigation.executor.dispatch_tool`.

---

## Criticality (config-driven)

Per-tool levels in **`config/tools.yaml`** and **`config/mcp.yaml`**. **`config/criticality.yaml`** documents levels. Unknown tools default to **SAFE**. The planner does not set criticality.

---

## Extending for production

| Area | What to change |
|------|----------------|
| Tools | `tools.py` + `config/tools.yaml` |
| MCP | `mcp_bridge.py`, `config/mcp.yaml` |
| Runbooks | `run_book/` |

---

## Adding a runbook for a new alert

1. Add `run_book/MyAlert.md`.
2. Map `alertname` → file in `run_book/index.yaml`.
3. Use **`default.md`** when unmatched.
