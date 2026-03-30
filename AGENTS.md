# AGENTS.md

This repository has an automated Python quality gate. If you generate or edit Python code, you are expected to leave it passing the configured `prek` hooks before you stop.

## Python Quality Gate

Python checks are enforced with `prek`, using Ruff for both linting and formatting.

- Hook config: [`.pre-commit-config.yaml`](/home/bjacklyn/ioss/.pre-commit-config.yaml)
- Ruff config: [`pyproject.toml`](/home/bjacklyn/ioss/pyproject.toml)
- CI workflow: [`.github/workflows/python_lint.yml`](/home/bjacklyn/ioss/.github/workflows/python_lint.yml)

## What Is Enforced

For Python files under `k8s_outage_orchestrator/` and `ioss-backend/`:

- `ruff-check` for linting and import sorting
- `ruff-format` for code formatting

Current Ruff baseline:

- Rules enabled: `E`, `F`, `I`
- `E501` is ignored for now, so legacy long lines do not block changes
- `k8s_outage_orchestrator/test_*.py` ignores `E402`

## Required Commands

If you touched Python files, run:

```bash
prek run --all-files --show-diff-on-failure
```

If you want to check Ruff directly:

```bash
ruff check k8s_outage_orchestrator ioss-backend --config pyproject.toml
ruff format --check k8s_outage_orchestrator ioss-backend
```

If formatting is needed:

```bash
ruff format k8s_outage_orchestrator ioss-backend
```

## Expectations For AI Agents

- Do not assume Python changes are done until `prek run --all-files` passes.
- If you change imports, expect Ruff to reorder them.
- Prefer small fixes that satisfy Ruff rather than weakening rules.
- Do not add new Python tooling unless explicitly requested. The current standard is `prek` + Ruff.
- Keep changes scoped to Python files under `k8s_outage_orchestrator/` and `ioss-backend/` unless the task explicitly requires broader repo changes.

## Install Notes

Recommended local installs:

```bash
uv tool install prek
uv tool install ruff
prek install
```

`prek install` sets up the local Git hook. CI independently runs the same checks on pull requests.
