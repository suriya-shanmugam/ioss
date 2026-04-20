# Runbook: PodOOMKilled

**Intent:** A container is being OOMKilled because its injected memory limit is too low for the process running inside it. The fault injects two things simultaneously: a `command` override (a memory-allocating process) and a reduced `resources.limits.memory`. Both must be corrected for the pod to recover. Diagnosis is already complete.

## Root cause pattern

The OOMKilled injector changes the container spec in two ways:
1. Overrides `command` with a busybox memory allocator that allocates more than the limit.
2. Sets `resources.limits.memory` (and `requests.memory`) to a low value (e.g. `32Mi`) that the allocator intentionally exceeds.

It also injects an `install-tools` init container and an `outage-tools` emptyDir volume. **These are harmless and do not need to be removed** — the pod will run fine with them present once `command` and `resources` are fixed.

## Why the command field is hard to remove via SSA

`resources_create_or_update` uses Server-Side Apply (SSA). SSA only removes a field from the live resource when the **applying manager** previously owned that field and the field is now absent from the submitted manifest. If the manager has never owned `command` (e.g. the field was injected by a different client via strategic merge patch), omitting `command` in the manifest does nothing — the field persists under the original manager.

**The two-step sequence is mandatory:**
- Step A: include `command` in the submitted manifest with `force=true` → SSA steals ownership of `command` and transfers it to `kubernetes-mcp-server`.
- Step B: omit `command` from the manifest with `force=true` → SSA removes `command` because `kubernetes-mcp-server` now owns it.

**`image` must be present in every container entry you submit.** Omitting `image` causes the API server to treat the entry as a new container definition, producing `"spec.template.spec.containers[N].image: Required value"`. Read the image from `resources_get` on the Deployment before constructing any patch.

## Remediation steps

### Step 1 — Fetch the live Deployment

- Tool: `mcp:kubernetes:resources_get`
- Args: `apiVersion: apps/v1`, `kind: Deployment`, `name: <name>`, `namespace: <namespace>`
- Extract and record:
  - `spec.template.spec.containers[0].name` — the container name (almost always `server` for Google microservices-demo)
  - `spec.template.spec.containers[0].image` — the container image URI
  - `spec.template.spec.containers[0].command` — the full injected command array
  - `spec.template.spec.containers[0].resources.limits.memory` — the current (injected) limit

### Step 2 — Find the original memory limit (optional but preferred)

- Tool: `mcp:kubernetes:resources_list`
- Args: `apiVersion: apps/v1`, `kind: ReplicaSet`, `namespace: <namespace>`, `labelSelector: app=<name>`
- The list output is truncated — **do NOT read `spec` from the list**. Read only `metadata.name` and `metadata.annotations["deployment.kubernetes.io/revision"]`.
- Note the current revision from the Deployment (`metadata.annotations["deployment.kubernetes.io/revision"]`). The previous RS has revision = current - 1.
- Tool: `mcp:kubernetes:resources_get` on that specific RS name to get its full spec.
- From that RS, extract `spec.template.spec.containers[0].resources` — this is the original memory limit before injection.
- **If this step fails or is too slow**, skip it and use `256Mi` as a safe fallback for the restored limit.

### Step 3 — SSA Step A: take ownership of `command`

Submit a manifest that **includes** a safe placeholder `command` with `force=true`. This transfers ownership of the `command` field from `outage-orchestrator` to the MCP field manager.

**Use this exact placeholder command — do NOT try to reproduce the injected awk command:**

```json
{
  "apiVersion": "apps/v1",
  "kind": "Deployment",
  "metadata": { "name": "<name>", "namespace": "<namespace>" },
  "spec": {
    "template": {
      "spec": {
        "containers": [{
          "name": "<container-name from Step 1>",
          "image": "<image from Step 1>",
          "command": ["/tools/busybox", "sleep", "3600"]
        }]
      }
    }
  }
}
```

- Tool: `mcp:kubernetes:resources_create_or_update`, `force: true`
- Submit **only one container entry**. Do NOT include `initContainers`, volumes, or a second containers entry.
- Use `["/tools/busybox", "sleep", "3600"]` — not the injected awk command. The awk program contains embedded double-quotes that are prone to JSON encoding errors when reproduced by the planner, causing the field to be silently dropped from the payload. The placeholder has no special characters and is guaranteed safe. `/tools/busybox` is always available because the `install-tools` init container copies it. The pod will run `sleep 3600` (no memory allocation, no crash) during the brief Step 3→4 window.
- SSA ownership transfer is field-path-based, not value-based — any submitted `command` value with `force=true` steals the field from the previous owner.

**Verify Step 3 succeeded before proceeding to Step 4:**

After Step 3's `raw_result` is returned, check `spec.template.spec.containers[0].command` in the returned spec:
- If it equals `["/tools/busybox", "sleep", "3600"]` → ownership transferred. Proceed to Step 4.
- If it still shows the original awk command → Step 3 silently failed to include `command` in the payload. Retry Step 3 once with the same placeholder manifest before proceeding.

### Step 4 — SSA Step B: remove `command` and restore `resources`

Submit a manifest that **omits** `command` and includes the restored memory limit with `force=true`. Since `kubernetes-mcp-server` now owns `command`, its absence deletes it from the live resource.

```json
{
  "apiVersion": "apps/v1",
  "kind": "Deployment",
  "metadata": { "name": "<name>", "namespace": "<namespace>" },
  "spec": {
    "template": {
      "spec": {
        "containers": [{
          "name": "<container-name from Step 1>",
          "image": "<image from Step 1>",
          "resources": {
            "requests": { "memory": "<original from Step 2, or 256Mi>" },
            "limits":   { "memory": "<original from Step 2, or 256Mi>" }
          }
        }]
      }
    }
  }
}
```

- Tool: `mcp:kubernetes:resources_create_or_update`, `force: true`
- `command` is intentionally absent — this is what deletes it.

### Step 5 — Verify

- Tool: `mcp:kubernetes:resources_get` on the Deployment
- Confirm **both** of the following:
  1. `spec.template.spec.containers[0].command` is absent from the spec.
  2. `spec.template.spec.containers[0].resources.limits.memory` is NOT `32Mi`.
- Only set `execution_complete: true` after both are confirmed.
- If `command` is still present after Step 4, it means Step 3 did not transfer ownership (the placeholder was not reflected in Step 3's result). Do not retry — set `execution_complete: true` and report the blocker.

## Fallback — rollout undo via pods_exec

**Not recommended.** Application containers in Google microservices-demo are distroless and do not have `kubectl` in their PATH. Executing `kubectl rollout undo` via `pods_exec` into any of these pods will fail with `"executable file not found in $PATH"`.

## Rules

1. Always fetch the live Deployment before patching — never construct a manifest from scratch.
2. **`image` is required** in every container entry submitted to `resources_create_or_update`. Omitting it causes a "Required value" error.
3. **Two steps are mandatory for `command` removal.** A single SSA apply omitting `command` will NOT delete it if the field was set by a different manager.
4. **Do NOT set `execution_complete: true` after Step 3 alone.** Removing `command` is not sufficient — Step 4 (resources restore) is mandatory.
5. **Do NOT delete OOMKilled pods as a remediation step.** Pod deletion without fixing the Deployment spec immediately recreates the same broken pod.
6. The `resource` argument to `resources_create_or_update` must be a **serialized JSON string**, not a dict/object.
7. Always set `force: true` on `resources_create_or_update` when patching Deployment templates.
8. Never set `resources.limits.memory` lower than `resources.requests.memory` — Kubernetes will reject the manifest.
9. The `install-tools` init container and `outage-tools` volume are **harmless** — do not spend tool calls trying to remove them.
10. **Do NOT use `$patch: replace` or any Strategic Merge Patch directives** — `resources_create_or_update` uses SSA and SMP directives are silently ignored or cause errors.
