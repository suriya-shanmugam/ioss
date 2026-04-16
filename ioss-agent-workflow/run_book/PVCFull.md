# Runbook: PVCFull

**Intent:** A PVC-backed volume has been filled to 100% capacity by an injected `pvc-filler` sidecar container. Diagnosis is already complete. Free the disk space by deleting the fill file from within the sidecar, then verify disk usage drops below 100%. Do NOT remove the `pvc-filler` sidecar until AFTER disk usage is confirmed < 100% — the orchestrator resolution check execs into `pvc-filler` and will return unresolved if the container is gone.

## Root cause pattern

The PVCFull injector patches the Deployment spec to add a second container named `pvc-filler` (image: `busybox:latest`) that:
1. Mounts the target PVC at `<mount_path>`.
2. Runs `dd if=/dev/zero of=<mount_path>/.pvc-fill.dat bs=1M || true; sleep infinity` to fill the volume to capacity.

The application container continues running but any write to the PVC fails with `No space left on device`. The `pvc-filler` container itself stays in `Running` state (it transitions to `sleep infinity` after `dd` completes).

**This fault does NOT modify the application container's `command`, `image`, or `resources`.** Only the fill file and the sidecar need to be addressed.

## Critical ordering constraint

The orchestrator verifies resolution by exec-ing `df -P <mount_path> | tail -1 | awk '{print $5}'` **inside the `pvc-filler` container**. If `pvc-filler` is absent when the check runs, resolution returns `False` and the scenario remains marked as unresolved — even if the disk is actually free. Therefore:

> **Delete the fill file first. Verify disk usage < 100% second. Only then remove the sidecar (optional cleanup).**

## Remediation steps

### Step 1 — Identify the pod and mount path

- Tool: `mcp:kubernetes:pods_list`
- Args: `namespace: <namespace from diagnosis_context>`
- Filter for pods belonging to the target Deployment (check `metadata.labels.app` or `metadata.ownerReferences`).
- From among these pods, select one that is `Running` and has a container named `pvc-filler`.
- Record: `metadata.name` of that pod (needed for exec).
- The `mount_path` is available in `diagnosis_context` (look for `fault.parameters.mount_path`, `candidate_targets`, or hypothesis evidence). If not explicitly present, it can also be read from the Deployment spec (see Step 1b).

### Step 1b — Fetch mount path from Deployment if not in diagnosis_context (optional)

- Tool: `mcp:kubernetes:resources_get`
- Args: `apiVersion: apps/v1`, `kind: Deployment`, `name: <deployment-name>`, `namespace: <namespace>`
- Locate the `pvc-filler` container entry under `spec.template.spec.containers`.
- Read its `volumeMounts[0].mountPath` — this is the `<mount_path>` used by the fill command.

### Step 2 — Delete the fill file

Exec into the `pvc-filler` container of the pod found in Step 1 and remove the fill file.

- Tool: `mcp:kubernetes:pods_exec`
- Args:
  - `name`: `<pod-name from Step 1>`
  - `namespace`: `<namespace>`
  - `container`: `pvc-filler`
  - `command`: `["rm", "-f", "<mount_path>/.pvc-fill.dat"]`

A return code of `0` means the file was removed. A non-zero return code may mean the file was already gone (acceptable) or exec failed (see Fallback).

### Step 3 — Verify disk usage is below 100%

Exec into the same `pvc-filler` container and check the current disk usage percentage.

- Tool: `mcp:kubernetes:pods_exec`
- Args:
  - `name`: `<pod-name from Step 1>`
  - `namespace`: `<namespace>`
  - `container`: `pvc-filler`
  - `command`: `["sh", "-c", "df -P <mount_path> | tail -1 | awk '{print $5}'"]`

Parse the stdout. Expected output is a percentage string such as `"12%"`. Strip the `%` sign and parse as an integer.

- If `< 100` → disk is free. Proceed to Step 4.
- If `== 100` → file deletion did not free space. See Fallback.
- If exec fails or stdout is empty → see Fallback.

### Step 4 — Remove the pvc-filler sidecar (cleanup, mandatory for full remediation)

Now that disk usage is confirmed < 100%, remove the sidecar from the Deployment. This requires a two-step SSA sequence because the `pvc-filler` container entry was injected by a different field manager (`outage-orchestrator`) and SSA will not remove it unless `kubernetes-mcp-server` first claims ownership.

**Pre-step — Fetch the live Deployment:**

- Tool: `mcp:kubernetes:resources_get`
- Args: `apiVersion: apps/v1`, `kind: Deployment`, `name: <deployment-name>`, `namespace: <namespace>`
- Record:
  - `spec.template.spec.containers` — the full list, noting the index of `pvc-filler`
  - `spec.template.spec.containers[0].name` — the primary application container name
  - `spec.template.spec.containers[0].image` — the primary application container image

**Step 4a — Steal ownership of the `pvc-filler` container entry:**

Submit a manifest that includes the `pvc-filler` container with its current spec, with `force: true`. This transfers field ownership to `kubernetes-mcp-server`.

```json
{
  "apiVersion": "apps/v1",
  "kind": "Deployment",
  "metadata": { "name": "<deployment-name>", "namespace": "<namespace>" },
  "spec": {
    "template": {
      "spec": {
        "containers": [
          {
            "name": "pvc-filler",
            "image": "busybox:latest",
            "command": ["/bin/sh", "-c", "dd if=/dev/zero of=<mount_path>/.pvc-fill.dat bs=1M || true; sleep infinity"]
          }
        ]
      }
    }
  }
}
```

- Tool: `mcp:kubernetes:resources_create_or_update`, `force: true`
- The `resource` argument MUST be a **serialized JSON string**, not a dict/object.
- Submit ONLY the `pvc-filler` container entry — do NOT include the primary application container here, to avoid accidentally overwriting its spec.

**Step 4b — Remove the `pvc-filler` container entry:**

Submit the same manifest but with the `containers` list containing only the primary application container (i.e., `pvc-filler` is absent). SSA will remove `pvc-filler` because `kubernetes-mcp-server` now owns it.

```json
{
  "apiVersion": "apps/v1",
  "kind": "Deployment",
  "metadata": { "name": "<deployment-name>", "namespace": "<namespace>" },
  "spec": {
    "template": {
      "spec": {
        "containers": [
          {
            "name": "<primary-container-name>",
            "image": "<primary-container-image>"
          }
        ]
      }
    }
  }
}
```

- Tool: `mcp:kubernetes:resources_create_or_update`, `force: true`
- `pvc-filler` is intentionally absent — this is what deletes it.

### Step 5 — Final verification

- Tool: `mcp:kubernetes:resources_get` on the Deployment
- Confirm `pvc-filler` is no longer present in `spec.template.spec.containers`.
- Tool: `mcp:kubernetes:pods_list`
- Confirm all pods for the Deployment are `Running` and `Ready` (no `pvc-filler` container in their status).
- Only set `execution_complete: true` after both are confirmed.

## Fallback — disk not freed after rm

If Step 3 shows usage still at 100% after deleting `.pvc-fill.dat`:

1. Exec again to list all large files in the mount path:
   - `command`: `["sh", "-c", "df -P <mount_path> && du -sh <mount_path>/*"]`
2. Remove any remaining fill files found.
3. Re-run the Step 3 verification exec.
4. If exec into `pvc-filler` keeps failing (pod restarted, container not running), list pods again and find a new running instance of `pvc-filler`. If no running instance exists, the sidecar may have crashed — in this case check whether disk was already freed by the `dd` command completing with an error.

## Rules

1. **Delete the fill file before removing the sidecar.** The orchestrator resolution check runs inside `pvc-filler`. Removing the sidecar first makes the resolution check fail even if disk is free.
2. **Do NOT modify the primary application container** — its `command`, `image`, `resources`, or `readinessProbe` are untouched by this fault and must not be changed.
3. **Do NOT delete pods** — the application pods are running normally; only the PVC is full. Pod deletion wastes time and does not free disk space.
4. The `resource` argument to `resources_create_or_update` must be a **serialized JSON string**, not a dict/object.
5. Always set `force: true` on `resources_create_or_update`.
6. Scope all actions to `diagnosis_context.scope.namespace` and `diagnosis_context.candidate_targets`.
7. **Do NOT expand the PVC storage size** — that is not required. Freeing the fill file is sufficient and is the expected remediation path.
8. `command` in `pods_exec` must be passed as a **list of strings**, not a plain string.
