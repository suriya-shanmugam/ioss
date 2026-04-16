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
- The current value of `image` — also required for Step 1 and Step 2 (to steal and then retain it)
- You do NOT need the full manifest to proceed. Do NOT bail out due to truncation.
  Construct the SSA patch manifest using only name, namespace, container name, the command value, and the image value you observed.

**Step 1 — Steal field ownership:**
- Submit a minimal manifest that **includes** `command` with its current value, plus `force=true`.
- Minimal manifest shape (only these fields are needed — include BOTH `image` and `command`):
  ```json
  {
    "apiVersion": "apps/v1",
    "kind": "Deployment",
    "metadata": { "name": "<name>", "namespace": "<namespace>" },
    "spec": {
      "template": {
        "spec": {
          "containers": [{ "name": "<container-name>", "image": "<current-image>", "command": ["<arg1>", "<arg2>", ...] }]
        }
      }
    }
  }
  ```
- CRITICAL — `resource` must be passed as a **serialized JSON string**, not a dict or object. Serialize the manifest above with `JSON.stringify` (or equivalent) before passing to `resources_create_or_update`. If passed as an object, the tool performs a strategic merge patch (Update) instead of SSA Apply and `force=true` will NOT steal field ownership — the two-step sequence will silently fail.
- CONTAINER NAME: Use the container name exactly as it appears in the live spec — NOT the deployment name. For Google microservices-demo workloads the container is almost always named `server`. If you are unsure and cannot fetch the manifest, default to `server`. Using the wrong name will cause SSA to attempt to ADD a new container (requiring `image`) instead of patching the existing one.
- SCHEMA WARNING: `metadata` belongs at the top level only. Do NOT add `metadata` under `spec.template.spec` — that field does not exist in the Deployment schema and will cause a validation error. The correct nesting is: `spec` → `template` → `spec` → `containers`.
- This transfers ownership of both `command` and `image` to `kubernetes-mcp-server`.

**Step 1 verification — Confirm ownership transfer (mandatory before Step 2):**
Inspect `metadata.managedFields` in the resource returned by Step 1. You must confirm ALL of the following:

1. There is an entry where `manager` equals `kubernetes-mcp-server` AND `operation` equals `Apply`.
2. That entry's timestamp is AFTER the time you submitted Step 1 (i.e., it is not a leftover entry from a previous session).
3. That entry's `fieldsV1` explicitly contains BOTH `f:command: {}` AND `f:image: {}` nested under the container path (e.g. `f:spec.f:template.f:spec.f:containers.k:{name:server}.f:command` and `...f:image`).

If ANY of these three checks fails → ownership transfer failed. Do NOT proceed to Step 2. Go directly to the **Rollback alternative** below.

**Step 2 — Remove the field:**
- Submit the same minimal manifest but with `command` omitted and `image` retained, plus `force=true`.
- Manifest shape for Step 2:
  ```json
  {
    "apiVersion": "apps/v1",
    "kind": "Deployment",
    "metadata": { "name": "<name>", "namespace": "<namespace>" },
    "spec": {
      "template": {
        "spec": {
          "containers": [{ "name": "<container-name>", "image": "<current-image>" }]
        }
      }
    }
  }
  ```
- Because `kubernetes-mcp-server` now owns both `command` and `image`, the absence of `command` in this apply deletes it from the live resource while `image` is explicitly retained.

**Verification (mandatory — perform ALL checks before reporting success):**

Check 1 — Spec check: Call `mcp:kubernetes:resources_get` on the Deployment. If `command` is still present in `spec.template.spec.containers[0]`, the update failed → go to Rollback alternative.

Check 2 — Template hash check: Call `mcp:kubernetes:pods_list` and examine the `pod-template-hash` label on the pods. If ALL pods still carry the SAME hash they had before Step 2 (i.e., no new-hash pods are appearing), the Deployment template did NOT actually change → go to Rollback alternative. A successful update creates a new ReplicaSet with a different hash and Kubernetes automatically starts a rolling replacement — you do NOT need to delete pods manually.

DO NOT delete pods in Case 2 under any circumstances. Pod deletion is only appropriate in Case 1 (transient crash where the spec is already correct). Deleting a pod whose ReplicaSet still has the faulty template is a no-op — the ReplicaSet immediately spawns a replacement with the same broken spec.

**Rollback alternative — trigger when ANY of the following is true:**
- Step 1 verification fails (ownership not transferred, stale timestamp, or `f:command`/`f:image` absent)
- Verification Check 1 shows `command` is still in the spec after Step 2
- Verification Check 2 shows no new pod-template-hash pods are appearing
- `resources_create_or_update` raises an error on either step

IMPORTANT: microservices-demo containers do NOT have `kubectl` installed. Do NOT attempt `pods_exec kubectl rollout undo` — it will fail with "executable not found".

Kubectl-free rollback — use a three-step SSA sequence (same mechanism as the main fix, but treated as a fresh attempt):

Step A: Call `mcp:kubernetes:resources_get` to confirm the current live `image` and `command` values.

Step B: Submit an SSA manifest including BOTH `image` and `command` (with their current values), serialized as a JSON string, with `force=true`. This steals both fields from `outage-orchestrator`:
```json
{
  "apiVersion": "apps/v1",
  "kind": "Deployment",
  "metadata": { "name": "<name>", "namespace": "<namespace>" },
  "spec": {
    "template": {
      "spec": {
        "containers": [{ "name": "<container-name>", "image": "<current-image>", "command": ["<arg1>", ...] }]
      }
    }
  }
}
```

Step C: Submit an SSA manifest with only `image` (no `command`), serialized as a JSON string, with `force=true`. This removes `command` while retaining `image`:
```json
{
  "apiVersion": "apps/v1",
  "kind": "Deployment",
  "metadata": { "name": "<name>", "namespace": "<namespace>" },
  "spec": {
    "template": {
      "spec": {
        "containers": [{ "name": "<container-name>", "image": "<current-image>" }]
      }
    }
  }
}
```

After Step C, verify via `mcp:kubernetes:resources_get` that `command` is absent from the container spec, then verify via `mcp:kubernetes:pods_list` that new pods with a different `pod-template-hash` appear and reach `Running`.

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
