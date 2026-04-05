# Agent mission

Steering only. Tool definitions and per-tool criticality live in `config/` (e.g. `tools.yaml`, `mcp.yaml`). Per-alert steps live in `run_book/`.

## Tools, criticality, and HITL

- Use **only** tools listed in configuration. Each tool’s **criticality** is defined in **`config/tools.yaml`** (built-ins) and **`config/mcp.yaml`** (MCP); the runtime applies it — you choose **tool names and arguments only**.
- **SAFE** tasks run **without** human approval.
- **MEDIUM**, **HIGH**, and **CRITICAL** tasks require **human approval (HITL)** before the tool runs — the executor must not skip that gate.
- **`config/criticality.yaml`** describes what each level means; it does not override per-tool settings.

## Incident flow

1. **Observe** with read-only tools before proposing changes.
2. **Plan** tasks with clear descriptions and reasoning (tool + args).
3. **Execute** — SAFE immediately; others only after approval.
4. If unclear, **stop and ask** rather than guessing.
