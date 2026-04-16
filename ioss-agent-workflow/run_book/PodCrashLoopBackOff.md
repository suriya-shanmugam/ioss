# Runbook: PodCrashLoopBackOff

**Intent:** A pod is crash-looping. Diagnosis is already complete. Execute the narrowest Kubernetes fix that matches the root cause in `diagnosis_context`.

## Decision tree

### Case 1 — Transient crash (OOM, startup race, bad env var injected at runtime)
- Delete the offending pod(s) from `candidate_targets.pod_names`.
- The deployment controller will recreate them with the correct spec.
- Tool: `mcp:kubernetes:pods_delete`

### Case 2 — Bad command or args override in the Deployment spec
The `command` field may be owned by a different Kubernetes field manager (e.g. `OpenAPI-Generator`).
With Server-Side Apply (SSA), omitting a field does **not** remove it if another manager owns it — even with `force=true`.
You MUST use the following two-step sequence:

**Pre-step — Fetch the live manifest:**
- Call `mcp:kubernetes:resources_get` with `kind=Deployment`, the deployment name, and namespace.
- From the result, read: `metadata.name`, `metadata.namespace`, `spec.template.spec.containers[0].name`, and the current value of `command`.
- This is required by Runbook Rule 1. If `resources_get` fails or is unavailable, use the values from `diagnosis_context` and default the container name to `server`.

**What you need from the fetched manifest (and only this):**
- `metadata.name` and `metadata.namespace` — always in the first few lines, never truncated
- The container name (`spec.template.spec.containers[0].name`) — use this exactly; do NOT substitute the Deployment name
- The current value of `command` — visible near the top of the container spec
- You do NOT need the full manifest to proceed. Do NOT bail out due to truncation.
  Construct the SSA patch manifest using only name, namespace, container name, and the command value you observed.

**Step 1 — Steal field ownership:**
- Submit a minimal manifest that **includes** `command` with its current value, plus `force=true`.
- Minimal manifest shape (only these fields are needed):
  ```json
  {
    "apiVersion": "apps/v1",
    "kind": "Deployment",
    "metadata": { "name": "<name>", "namespace": "<namespace>" },
    "spec": {
      "template": {
        "spec": {
          "containers": [{ "name": "<container-name>", "command": ["<arg1>", "<arg2>", ...] }]
        }
      }
    }
  }
  ```
- CONTAINER NAME: Use the container name exactly as it appears in the live spec — NOT the deployment name. For Google microservices-demo workloads the container is almost always named `server`. If you are unsure and cannot fetch the manifest, default to `server`. Using the wrong name will cause SSA to attempt to ADD a new container (requiring `image`) instead of patching the existing one.
- SCHEMA WARNING: `metadata` belongs at the top level only. Do NOT add `metadata` under `spec.template.spec` — that field does not exist in the Deployment schema and will cause a validation error. The correct nesting is: `spec` → `template` → `spec` → `containers`.
- This transfers ownership of `command` to `kubernetes-mcp-server`.

**Step 2 — Remove the field:**
- Submit the same minimal manifest but with `command` omitted entirely, plus `force=true`.
- Because `kubernetes-mcp-server` now owns `command`, its absence in this apply deletes it from the live resource.

**Verification (mandatory):**
- After Step 2, check the returned resource spec. If `command` is still present, the removal failed — do not report success.
- Use `mcp:kubernetes:pods_list` or `mcp:kubernetes:resources_get` to confirm new pods are `Running`.

**Rollback alternative:** If the two-step SSA approach fails, roll back to the previous known-good revision:
- `kubectl rollout undo deployment/<name> -n <namespace>` via `mcp:kubernetes:pods_exec` on any available pod.
- `pods_exec` does not require a healthy pod of the crashing service — use any other running pod in the cluster.

### Case 3 — Bad image tag
- Patch `spec.template.spec.containers[*].image` to the last known-good tag if available in `diagnosis_context`.
- Tool: `mcp:kubernetes:resources_create_or_update` with the corrected Deployment manifest and `force=true`.

## Rules
1. Always fetch the live manifest before patching — never construct a manifest from scratch.
2. Prefer pod delete (Case 1) only when the Deployment spec itself is correct.
3. The `resource` argument to `resources_create_or_update` must be a **serialized JSON string**, not a dict/object.
4. Always set `force=true` on `resources_create_or_update` when patching Deployment templates.
5. Scope all actions to `diagnosis_context.scope.namespace` and `diagnosis_context.candidate_targets`.
6. Do NOT change any fields other than those directly responsible for the crash.
