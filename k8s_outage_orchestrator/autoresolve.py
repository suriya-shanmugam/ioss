import asyncio
import json
import logging

logger = logging.getLogger("autobots")


async def run_kubectl(cmd: str):
    logger.info(f"[AUTOBOT] Executing: {cmd}")
    process = await asyncio.create_subprocess_shell(
        cmd, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE
    )
    stdout, stderr = await process.communicate()

    if process.returncode == 0:
        logger.info(f"[AUTOBOT] Success: {stdout.decode().strip()}")
        return True
    else:
        logger.error(
            f"[AUTOBOT] Failed (exit code {process.returncode}): {stderr.decode().strip()}"
        )
        return False


async def resolve_crash_loop_back_off(scenario: dict):
    target = scenario.get("target", {})
    cmd = f"kubectl rollout undo {target['kind'].lower()} {target['name']} -n {target['namespace']}"
    await run_kubectl(cmd)


async def resolve_image_pull_back_off(scenario: dict):
    target = scenario.get("target", {})
    cmd = f"kubectl rollout undo {target['kind'].lower()} {target['name']} -n {target['namespace']}"
    await run_kubectl(cmd)


async def resolve_pending_resource_exhaustion(scenario: dict):
    target = scenario.get("target", {})
    fault = scenario.get("fault", {})
    container_name = fault.get("parameters", {}).get("container_name", target["name"])

    patch = json.dumps(
        {
            "spec": {
                "template": {
                    "spec": {
                        "containers": [
                            {
                                "name": container_name,
                                "resources": {
                                    "requests": {"cpu": "50m", "memory": "64Mi"},
                                    "limits": {"cpu": "200m", "memory": "128Mi"},
                                },
                            }
                        ]
                    }
                }
            }
        }
    )
    cmd = f"kubectl patch {target['kind'].lower()} {target['name']} -n {target['namespace']} -p '{patch}'"
    await run_kubectl(cmd)


async def resolve_endpoints_not_ready(scenario: dict):
    target = scenario.get("target", {})
    fault = scenario.get("fault", {})
    container_name = fault.get("parameters", {}).get("container_name", target["name"])

    patch = json.dumps(
        {
            "spec": {
                "template": {
                    "spec": {
                        "containers": [
                            {"name": container_name, "readinessProbe": {"timeoutSeconds": 5}}
                        ]
                    }
                }
            }
        }
    )
    cmd = f"kubectl patch {target['kind'].lower()} {target['name']} -n {target['namespace']} -p '{patch}'"
    await run_kubectl(cmd)


async def resolve_oom_killed(scenario: dict):
    target = scenario.get("target", {})
    fault = scenario.get("fault", {})
    container_name = fault.get("parameters", {}).get("container_name", target["name"])

    patch = json.dumps(
        {
            "spec": {
                "template": {
                    "spec": {
                        "containers": [
                            {"name": container_name, "resources": {"limits": {"memory": "128Mi"}}}
                        ]
                    }
                }
            }
        }
    )
    cmd = f"kubectl patch {target['kind'].lower()} {target['name']} -n {target['namespace']} -p '{patch}'"
    await run_kubectl(cmd)


async def resolve_pvc_full(scenario: dict):
    target = scenario.get("target", {})
    # For PVC the target name is the deployment (frontend), but the PVC is usually named something specific like <name>-data
    # Here we assume the PVC is frontend-data based on our implementation logic.
    pvc_name = target["name"] + "-data"

    patch = '{"spec":{"resources":{"requests":{"storage":"2Gi"}}}}'
    cmd = f"kubectl patch pvc {pvc_name} -n {target['namespace']} -p '{patch}'"
    await run_kubectl(cmd)


async def resolve_hpa_max_replicas_reached(scenario: dict):
    target = scenario.get("target", {})

    patch = '{"spec":{"maxReplicas":5}}'
    cmd = f"kubectl patch hpa {target['name']} -n {target['namespace']} -p '{patch}'"
    await run_kubectl(cmd)


# Map Fault Types to their resolution handler
RESOLVER_MAP = {
    "CrashLoopBackOff": resolve_crash_loop_back_off,
    "ImagePullBackOff": resolve_image_pull_back_off,
    "PendingResourceExhaustion": resolve_pending_resource_exhaustion,
    "EndpointsNotReady": resolve_endpoints_not_ready,
    "OOMKilled": resolve_oom_killed,
    "PVCFull": resolve_pvc_full,
    "HPAMaxReplicasReached": resolve_hpa_max_replicas_reached,
}


async def trigger_resolution(scenario_data: dict):
    fault_type = scenario_data.get("fault", {}).get("type")
    if not fault_type:
        logger.error("[AUTOBOT] Missing fault.type in scenario_data")
        return

    resolver = RESOLVER_MAP.get(fault_type)
    if not resolver:
        logger.warning(f"[AUTOBOT] No resolution strategy defined for fault type: {fault_type}")
        return

    logger.info(f"[AUTOBOT] Attempting to auto-resolve fault: {fault_type}")
    await resolver(scenario_data)
