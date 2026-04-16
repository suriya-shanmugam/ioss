# Runbook: PodPendingUnschedulable

**Intent:** One or more pods are stuck in `Pending` state because the Deployment's container resource requests were set to values that exceed any available node's capacity (e.g. `cpu: "999"`, `memory: "999Gi"`). Diagnosis is already complete. Restore the resource requests and limits to feasible values using the narrowest Kubernetes fix that matches the root cause in `diagnosis_context`.

## Root cause pattern

The PendingResourceExhaustion injector patches `spec.template.spec.containers[0].resources.requests` (and optionally `limits`) to impossibly large values. The Kubernetes scheduler cannot find a node that satisfies these requests, so every new pod remains `Pending` with the reason `Unschedulable`.

Kubernetes events will show messages such as:
```
0/N nodes are available: N Insufficient cpu, N Insufficient memory.
preemption: 0/N nodes are available: N No preemption victims found for incoming pod.
```

**This fault does NOT inject a `command` override.** Unlike `PodOOMKilled` or `PodCrashLoopBackOff`, pods are never scheduled and never start — there is nothing running to kill. The only field that needs to be corrected is `resources`.

It may also inject an `install-tools` init container and an `outage-tools` emptyDir volume. **These are harmless and do not need to be removed** — the pod will run fine once `resources` is fixed.

## Why a single SSA patch is sufficient

`resources_create_or_update` uses Server-Side Apply (SSA). Unlike the `command` field (which requires a two-step ownership steal), `resources.requests` and `resources.limits` can be overwritten in a single apply because the agent is setting a value (not removing one). SSA will merge the submitted `resources` block on top of the live spec, replacing the injected values with the correct ones. No two-step sequence is needed.

**`image` must be present in every container entry you submit.** Omitting `image` causes the API server to treat the entry as a new container definition, producing `"spec.template.spec.containers[N].image: Required value"`. Read the image from `resources_get` on the Deployment before constructing any patch.

## Remediation steps

### Step 1 — Fetch the live Deployment

- Tool: `mcp:kubernetes:resources_get`
- Args: `apiVersion: apps/v1`, `kind: Deployment`, `name: <name>`, `namespace: <namespace>`
- Extract and record:
  - `spec.template.spec.containers[0].name` — the container name
  - `spec.template.spec.containers[0].image` — the container image URI
  - `spec.template.spec.containers[0].resources.requests.cpu` — current (injected) CPU request
  - `spec.template.spec.containers[0].resources.requests.memory` — current (injected) memory request

### Step 2 — Find the original resource values (optional but preferred)

- Tool: `mcp:kubernetes:resources_list`
- Args: `apiVersion: apps/v1`, `kind: ReplicaSet`, `namespace: <namespace>`, `labelSelector: app=<name>`
- The list output is truncated — **do NOT read `spec` from the list**. Read only `metadata.name` and `metadata.annotations["deployment.kubernetes.io/revision"]`.
- Note the current revision from the Deployment (`metadata.annotations["deployment.kubernetes.io/revision"]`). The previous RS has revision = current - 1.
- Tool: `mcp:kubernetes:resources_get` on that specific RS name to get its full spec.
- From that RS, extract `spec.template.spec.containers[0].resources` — this is the original resource spec before injection.
- **If this step fails or is too slow**, skip it and use these safe fallbacks:
  - `requests.cpu: "100m"`, `requests.memory: "128Mi"`
  - `limits.cpu: "200m"`, `limits.memory: "256Mi"`

### Step 3 — Patch the Deployment with restored resource values

Submit a single SSA manifest with `force: true`. Include both `requests` and `limits`; if only `requests` was available from Step 2, set `limits` to at least the same values (limits must be ≥ requests).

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
            "requests": {
              "cpu": "<original from Step 2, or 100m>",
              "memory": "<original from Step 2, or 128Mi>"
            },
            "limits": {
              "cpu": "<original from Step 2, or 200m>",
              "memory": "<original from Step 2, or 256Mi>"
            }
          }
        }]
      }
    }
  }
}
```

- Tool: `mcp:kubernetes:resources_create_or_update`, `force: true`
- Submit **only one container entry**. Do NOT include `initContainers`, volumes, or a second containers entry.

### Step 4 — Verify

- Tool: `mcp:kubernetes:pods_list` (or `resources_list` for Pods)
- Confirm new pods transition from `Pending` → `ContainerCreating` → `Running` and `Ready`.
- Tool: `mcp:kubernetes:resources_get` on the Deployment
- Confirm `spec.template.spec.containers[0].resources.requests.cpu` is no longer `"999"` (or equivalent such as `"999000m"`).
- Only set `execution_complete: true` after pods are confirmed `Running` and `Ready`.

## Rules

1. Always fetch the live Deployment before patching — never construct a manifest from scratch.
2. **`image` is required** in every container entry submitted to `resources_create_or_update`. Omitting it causes a "Required value" error.
3. **A single SSA patch is sufficient** to restore `resources`. Do NOT attempt the two-step command-ownership sequence — there is no `command` field to remove in this fault.
4. **Do NOT attempt to remove a `command` field** — none is injected by this fault. Trying to do so wastes tool calls and may corrupt the spec.
5. **Do NOT delete Pending pods** — they are not running. Deleting them without fixing the Deployment spec causes the controller to immediately recreate identical Pending pods.
6. The `resource` argument to `resources_create_or_update` must be a **serialized JSON string**, not a dict/object.
7. Always set `force: true` on `resources_create_or_update` when patching Deployment templates.
8. **`limits` must always be ≥ `requests`** — Kubernetes will reject the manifest otherwise.
9. The `install-tools` init container and `outage-tools` volume are **harmless** — do not spend tool calls trying to remove them.
10. Do NOT use `$patch: replace` or any Strategic Merge Patch directives — `resources_create_or_update` uses SSA and SMP directives are silently ignored or cause errors.
