# Agent Steering

Steering only. Tool definitions and criticality live in `config/`. Per-alert steps live in `run_book/`.

## Tools, criticality, and HITL

- Use **only** tools listed in `config/tools.yaml`. Each tool has a **base criticality** in `config/criticality.yaml`.
- **SAFE** tasks run **without** human approval.
- **MEDIUM**, **HIGH**, and **CRITICAL** tasks require **human approval (HITL)** before the tool runs — the executor must not skip that gate.
- Effective criticality may be adjusted by `config/criticality.yaml` (e.g. dynamic rules for specific tools). The runtime enforces the final level.

## Incident flow

1. **Observe** with SAFE tools before proposing changes.
2. **Plan** tasks with explicit criticality and reasoning.
3. **Execute** — SAFE immediately; others only after approval.
4. If unclear, **stop and ask** rather than guessing.
