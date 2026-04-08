# Runbook: PodImagePullBackOff

**Intent:** A pod is stuck in ImagePullBackOff due to an invalid or inaccessible image tag. Diagnosis is already complete. Restore the correct image using the narrowest Kubernetes fix that matches the root cause in `diagnosis_context`.

## Decision tree

### Case 1 — Known-good image available in diagnosis_context
If `diagnosis_context` contains the original/correct image (e.g. in `candidate_targets.original_image`, `hypothesis`, or evidence):
- Fetch the live Deployment manifest first to confirm the container name and the bad image currently set.
- Patch `spec.template.spec.containers[*].image` to the known-good tag.
- Tool: `mcp:kubernetes:resources_create_or_update` with a minimal SSA manifest and `force=true`.
- Minimal manifest shape (only these fields are needed):
  ```json
  {
    "apiVersion": "apps/v1",
    "kind": "Deployment",
    "metadata": { "name": "<name>", "namespace": "<namespace>" },
    "spec": {
      "template": {
        "spec": {
          "containers": [{ "name": "<container-name>", "image": "<correct-image>" }]
        }
      }
    }
  }
  ```
- CONTAINER NAME: Use the container name exactly as it appears in the live spec — NOT the deployment name. For Google microservices-demo workloads the container is almost always named `server`. If you cannot determine the container name from the manifest, default to `server`.
- SCHEMA WARNING: `metadata` belongs at the top level only. Do NOT add `metadata` under `spec.template.spec`. Correct nesting: `spec` → `template` → `spec` → `containers`.

### Case 2 — Correct image unknown; recover it from the previous ReplicaSet
If the correct image is not available in `diagnosis_context`, the previous known-good image
is always stored in the old ReplicaSet that the Deployment controller kept alive.

**Step 1 — List ReplicaSets for the deployment:**
- Tool: `mcp:kubernetes:resources_list`
- Args: `kind: ReplicaSet`, `namespace: <namespace>`, `labelSelector: app=<deployment-name>`
- Look for a ReplicaSet whose container image is NOT the bad image (e.g. not `nginx:invalid`).
  The old RS typically has `readyReplicas > 0` or `replicas > 0` while the new bad RS has
  `readyReplicas: 0`.

**Step 2 — Extract the correct image from the old ReplicaSet:**
- Read `spec.template.spec.containers[0].image` from the old RS.
- This is the image to restore.

**Step 3 — Patch the Deployment with the correct image:**
- Tool: `mcp:kubernetes:resources_create_or_update` with a minimal SSA manifest and `force=true`.
- Use the same manifest shape as Case 1, substituting the image recovered from the old RS.

**Fallback — rollout undo via pods_exec (only if kubectl is available in the target pod):**
- Run `kubectl rollout undo deployment/<name> -n <namespace>` via `mcp:kubernetes:pods_exec`.
- `command` MUST be passed as an array: `["kubectl", "rollout", "undo", "deployment/<name>", "-n", "<namespace>"]`
- Use any running pod from a DIFFERENT deployment — do NOT exec into a pod of the broken deployment.
- NOTE: Most minimal/distroless containers (e.g. Google microservices-demo) do NOT have kubectl.
  If the exec fails with "executable not found" or "invalid command argument", use the
  ReplicaSet inspection approach above instead.

## Verification (mandatory)
- After patching (Case 1 or Case 2 Step 3), inspect the returned resource spec and confirm
  `image` is the corrected value. If the bad image tag is still present, the patch failed.
- Use `mcp:kubernetes:pods_list` to confirm new pods reach `Running` and `Ready` state.
- If new pods still show `ImagePullBackOff`, the recovered image is also invalid — escalate.

## Rules
1. Always fetch the live manifest or list ReplicaSets before patching — never guess the image.
2. Do NOT exec into a pod belonging to the broken deployment — those pods cannot start.
3. The `resource` argument to `resources_create_or_update` must be a **serialized JSON string**, not a dict/object.
4. Always set `force=true` on `resources_create_or_update` when patching Deployment templates.
5. Scope all actions to `diagnosis_context.scope.namespace` and `diagnosis_context.candidate_targets`.
6. Do NOT change any fields other than `image`.
