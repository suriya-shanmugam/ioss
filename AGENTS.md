# AGENTS.md

This repository has an automated lint/format quality gate. If you generate or edit Python or frontend code, you are expected to leave it passing the configured `prek` hooks before you stop.

## Quality Gate

Checks are enforced with `prek`.

- Python uses Ruff for linting and formatting.
- Frontend code in `ioss-frontend/` uses ESLint for linting and Prettier for formatting.

- Hook config: [`.pre-commit-config.yaml`](/home/bjacklyn/ioss/.pre-commit-config.yaml)
- Ruff config: [`pyproject.toml`](/home/bjacklyn/ioss/pyproject.toml)
- CI workflow: [`.github/workflows/lint.yml`](/home/bjacklyn/ioss/.github/workflows/lint.yml)

## What Is Enforced

For Python files under `k8s_outage_orchestrator/` and `ioss-backend/`:

- `ruff-check` for linting and import sorting
- `ruff-format` for code formatting

For frontend files under `ioss-frontend/`:

- `eslint` for JavaScript/JSX linting
- `prettier` for formatting

Current Ruff baseline:

- Rules enabled: `E`, `F`, `I`
- `E501` is ignored for now, so legacy long lines do not block changes
- `k8s_outage_orchestrator/test_*.py` ignores `E402`

## Required Commands

If you touched Python or frontend files, run:

```bash
prek run --all-files --show-diff-on-failure
```

If you want to check Python directly:

```bash
ruff check k8s_outage_orchestrator ioss-backend --config pyproject.toml
ruff format --check k8s_outage_orchestrator ioss-backend
```

If you want to check the frontend directly:

```bash
cd ioss-frontend
npx eslint .
npx prettier --check .
```

If formatting is needed:

```bash
ruff format k8s_outage_orchestrator ioss-backend
cd ioss-frontend && npx prettier --write .
```

## Expectations For AI Agents

- Do not assume code changes are done until `prek run --all-files` passes.
- If you change imports, expect Ruff to reorder them.
- Prefer small fixes that satisfy Ruff rather than weakening rules.
- Do not add new lint or format tooling unless explicitly requested. The current standards are `prek` + Ruff for Python and ESLint + Prettier for the frontend.
- Keep changes scoped to the relevant project unless the task explicitly requires broader repo changes.

## Install Notes

Recommended local installs:

```bash
uv tool install prek
uv tool install ruff
cd ioss-frontend && npm ci
prek install
```

`prek install` sets up the local Git hook. CI independently runs the same checks on pull requests.
