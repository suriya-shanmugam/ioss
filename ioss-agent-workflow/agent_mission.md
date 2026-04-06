# Agent mission

Steering only. Tool definitions and per-tool criticality live in `config/` (e.g. `tools.yaml`, `mcp.yaml`). Per-alert steps live in `run_book/`.

## Tools and criticality

- Use **only** tools listed in configuration. Each tool’s **criticality** is defined in **`config/tools.yaml`** and **`config/mcp.yaml`**; the runtime applies it and you choose **tool names and arguments only**.
- Criticality describes blast radius and reversibility, not an approval gate.
- Prefer the narrowest remediation that matches the diagnosis context.
- **`config/criticality.yaml`** describes what each level means; it does not override per-tool settings.

## Incident flow

1. Use the provided **diagnosis_context** as the source of truth.
2. **Plan** tasks with clear descriptions and reasoning (tool + args).
3. **Execute** the smallest Kubernetes remediation that matches the diagnosis.
4. If unclear, stop automation and summarize the blocker instead of guessing.
