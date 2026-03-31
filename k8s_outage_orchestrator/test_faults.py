import pytest

from faults import (
    FAULTS,
    CrashLoopBackOffInjector,
    FaultInjector,
    ImagePullBackOffInjector,
    OOMKilledInjector,
    PendingResourceExhaustionInjector,
)
from models import (
    CrashLoopBackOffParameters,
    EndpointsNotReadyParameters,
    FaultParameters,
    HPAMaxReplicasReachedParameters,
    ImagePullBackOffParameters,
    OOMKilledParameters,
    PendingResourceExhaustionParameters,
    PVCFullParameters,
)
from orchestrator_types import AlertMatcher, FaultType, SimulationBaseline


def make_baseline(**overrides):
    defaults = dict(
        name="frontend",
        namespace="online-boutique",
        original_image=None,
        original_command=None,
        original_resources=None,
        original_readiness_probe=None,
        original_template_spec={},
        expected_replicas=1,
        alert_matchers=AlertMatcher(),
        resolved_target_container_name="web",
    )
    defaults.update(overrides)
    return SimulationBaseline(**defaults)


def test_fault_injector_base_not_implemented():
    injector = FaultInjector()
    with pytest.raises(NotImplementedError):
        injector.get_injection_patch("web", FaultParameters())
    with pytest.raises(NotImplementedError):
        injector.get_cleanup_patch("web", make_baseline())
    assert injector.get_stuck_replicaset_identifiers(FaultParameters()) is None


def test_image_pull_back_off_injector_default():
    injector = ImagePullBackOffInjector()
    patch = injector.get_injection_patch("web", ImagePullBackOffParameters())
    assert patch["spec"]["template"]["spec"]["containers"][0]["name"] == "web"
    assert patch["spec"]["template"]["spec"]["containers"][0]["image"] == "nginx:invalid"

    stuck_ids = injector.get_stuck_replicaset_identifiers(ImagePullBackOffParameters())
    assert stuck_ids == {"image": "nginx:invalid"}


def test_image_pull_back_off_injector_custom():
    injector = ImagePullBackOffInjector()
    patch = injector.get_injection_patch(
        "api", ImagePullBackOffParameters(invalid_image="custom:bad")
    )
    assert patch["spec"]["template"]["spec"]["containers"][0]["name"] == "api"
    assert patch["spec"]["template"]["spec"]["containers"][0]["image"] == "custom:bad"

    stuck_ids = injector.get_stuck_replicaset_identifiers(
        ImagePullBackOffParameters(invalid_image="custom:bad")
    )
    assert stuck_ids == {"image": "custom:bad"}


def test_image_pull_back_off_cleanup():
    injector = ImagePullBackOffInjector()
    cleanup = injector.get_cleanup_patch("web", make_baseline(original_image="nginx:good"))
    assert cleanup["spec"]["template"]["spec"]["containers"][0]["name"] == "web"
    assert cleanup["spec"]["template"]["spec"]["containers"][0]["image"] == "nginx:good"


def test_crash_loop_back_off_injector_default():
    injector = CrashLoopBackOffInjector()
    patch = injector.get_injection_patch("web", CrashLoopBackOffParameters())
    spec = patch["spec"]["template"]["spec"]
    assert spec["containers"][0]["name"] == "web"
    assert spec["containers"][0]["command"] == [
        "/tools/busybox",
        "sh",
        "-c",
        "echo 'Crashing...'; sleep 2; exit 1",
    ]
    assert {"name": "outage-tools", "mountPath": "/tools"} in spec["containers"][0]["volumeMounts"]
    assert spec["initContainers"][0]["name"] == "install-tools"
    assert spec["volumes"][0]["name"] == "outage-tools"

    stuck_ids = injector.get_stuck_replicaset_identifiers(CrashLoopBackOffParameters())
    assert stuck_ids == {
        "command": ["/tools/busybox", "sh", "-c", "echo 'Crashing...'; sleep 2; exit 1"]
    }


def test_crash_loop_back_off_injector_custom():
    injector = CrashLoopBackOffInjector()
    custom_cmd = ["exit", "1"]
    patch = injector.get_injection_patch(
        "api", CrashLoopBackOffParameters(crash_command=custom_cmd)
    )
    spec = patch["spec"]["template"]["spec"]
    assert spec["containers"][0]["name"] == "api"
    assert spec["containers"][0]["command"] == custom_cmd
    assert {"name": "outage-tools", "mountPath": "/tools"} in spec["containers"][0]["volumeMounts"]

    stuck_ids = injector.get_stuck_replicaset_identifiers(
        CrashLoopBackOffParameters(crash_command=custom_cmd)
    )
    assert stuck_ids == {"command": custom_cmd}


def test_crash_loop_back_off_cleanup():
    injector = CrashLoopBackOffInjector()
    cleanup = injector.get_cleanup_patch(
        "web",
        make_baseline(
            original_template_spec={
                "containers": [{"name": "web", "command": ["python", "app.py"]}]
            }
        ),
    )
    assert cleanup["spec"]["template"]["spec"]["$patch"] == "replace"
    assert cleanup["spec"]["template"]["spec"]["containers"][0]["name"] == "web"
    assert cleanup["spec"]["template"]["spec"]["containers"][0]["command"] == ["python", "app.py"]


def test_crash_loop_back_off_cleanup_no_command():
    injector = CrashLoopBackOffInjector()
    cleanup = injector.get_cleanup_patch(
        "web",
        make_baseline(original_template_spec={"containers": [{"name": "web", "command": None}]}),
    )
    assert cleanup["spec"]["template"]["spec"]["$patch"] == "replace"
    assert cleanup["spec"]["template"]["spec"]["containers"][0]["name"] == "web"
    assert cleanup["spec"]["template"]["spec"]["containers"][0]["command"] is None


def test_pending_resource_exhaustion_injector_default():
    injector = PendingResourceExhaustionInjector()
    patch = injector.get_injection_patch("web", PendingResourceExhaustionParameters())
    assert patch["spec"]["template"]["spec"]["containers"][0]["name"] == "web"
    assert (
        patch["spec"]["template"]["spec"]["containers"][0]["resources"]["requests"]["cpu"] == "999"
    )
    assert (
        patch["spec"]["template"]["spec"]["containers"][0]["resources"]["requests"]["memory"]
        == "999Gi"
    )
    assert patch["spec"]["template"]["spec"]["containers"][0]["resources"]["limits"]["cpu"] == "999"
    assert (
        patch["spec"]["template"]["spec"]["containers"][0]["resources"]["limits"]["memory"]
        == "999Gi"
    )

    stuck_ids = injector.get_stuck_replicaset_identifiers(PendingResourceExhaustionParameters())
    assert stuck_ids is None


def test_pending_resource_exhaustion_injector_custom():
    injector = PendingResourceExhaustionInjector()
    patch = injector.get_injection_patch(
        "web", PendingResourceExhaustionParameters(cpu="2000", memory="2Ti")
    )
    assert patch["spec"]["template"]["spec"]["containers"][0]["name"] == "web"
    assert (
        patch["spec"]["template"]["spec"]["containers"][0]["resources"]["requests"]["cpu"] == "2000"
    )
    assert (
        patch["spec"]["template"]["spec"]["containers"][0]["resources"]["requests"]["memory"]
        == "2Ti"
    )
    assert (
        patch["spec"]["template"]["spec"]["containers"][0]["resources"]["limits"]["cpu"] == "2000"
    )
    assert (
        patch["spec"]["template"]["spec"]["containers"][0]["resources"]["limits"]["memory"] == "2Ti"
    )


def test_pending_resource_exhaustion_cleanup():
    injector = PendingResourceExhaustionInjector()
    cleanup = injector.get_cleanup_patch(
        "web", make_baseline(original_resources={"limits": {"cpu": "1", "memory": "500Mi"}})
    )
    assert cleanup["spec"]["template"]["spec"]["containers"][0]["name"] == "web"
    assert cleanup["spec"]["template"]["spec"]["containers"][0]["resources"] == {
        "limits": {"cpu": "1", "memory": "500Mi"}
    }


def test_pending_resource_exhaustion_cleanup_none():
    injector = PendingResourceExhaustionInjector()
    cleanup = injector.get_cleanup_patch("web", make_baseline(original_resources=None))
    assert cleanup["spec"]["template"]["spec"]["containers"][0]["name"] == "web"
    assert cleanup["spec"]["template"]["spec"]["containers"][0]["resources"] is None


def test_oomkilled_injector_default():
    injector = OOMKilledInjector()
    patch = injector.get_injection_patch("web", OOMKilledParameters())
    spec = patch["spec"]["template"]["spec"]
    assert spec["containers"][0]["name"] == "web"
    assert spec["containers"][0]["command"] == [
        "/tools/busybox",
        "awk",
        'BEGIN { chunk=sprintf("%1048576s"," "); gsub(/ /,"A",chunk); for (i=0; i<48; i++) blocks[i]=chunk; while (1) system("/tools/busybox sleep 3600"); }',
    ]
    assert {"name": "outage-tools", "mountPath": "/tools"} in spec["containers"][0]["volumeMounts"]
    assert spec["initContainers"][0]["name"] == "install-tools"
    assert spec["volumes"][0]["name"] == "outage-tools"
    assert spec["containers"][0]["resources"]["requests"]["memory"] == "32Mi"
    assert spec["containers"][0]["resources"]["limits"]["memory"] == "32Mi"

    stuck_ids = injector.get_stuck_replicaset_identifiers(OOMKilledParameters())
    assert stuck_ids is None


def test_oomkilled_injector_custom():
    injector = OOMKilledInjector()
    patch = injector.get_injection_patch(
        "web", OOMKilledParameters(memory_limit="24Mi", memory_allocate="32Mi")
    )
    spec = patch["spec"]["template"]["spec"]
    assert spec["containers"][0]["name"] == "web"
    assert spec["containers"][0]["command"] == [
        "/tools/busybox",
        "awk",
        'BEGIN { chunk=sprintf("%1048576s"," "); gsub(/ /,"A",chunk); for (i=0; i<32; i++) blocks[i]=chunk; while (1) system("/tools/busybox sleep 3600"); }',
    ]
    assert spec["containers"][0]["resources"]["requests"]["memory"] == "24Mi"
    assert spec["containers"][0]["resources"]["limits"]["memory"] == "24Mi"


def test_oomkilled_injector_custom_command_override():
    injector = OOMKilledInjector()
    patch = injector.get_injection_patch(
        "web", OOMKilledParameters(memory="2Mi", oom_command=["custom", "hog"])
    )
    spec = patch["spec"]["template"]["spec"]
    assert spec["containers"][0]["command"] == ["custom", "hog"]
    assert spec["containers"][0]["resources"]["requests"]["memory"] == "2Mi"
    assert spec["containers"][0]["resources"]["limits"]["memory"] == "2Mi"


def test_oomkilled_cleanup():
    injector = OOMKilledInjector()
    cleanup = injector.get_cleanup_patch(
        "web",
        make_baseline(
            original_template_spec={
                "containers": [
                    {
                        "name": "web",
                        "command": ["python", "app.py"],
                        "resources": {"limits": {"cpu": "1", "memory": "500Mi"}},
                    }
                ]
            }
        ),
    )
    assert cleanup["spec"]["template"]["spec"]["$patch"] == "replace"
    assert cleanup["spec"]["template"]["spec"]["containers"][0]["name"] == "web"
    assert cleanup["spec"]["template"]["spec"]["containers"][0]["command"] == ["python", "app.py"]
    assert cleanup["spec"]["template"]["spec"]["containers"][0]["resources"] == {
        "limits": {"cpu": "1", "memory": "500Mi"}
    }


def test_oomkilled_cleanup_none():
    injector = OOMKilledInjector()
    cleanup = injector.get_cleanup_patch(
        "web",
        make_baseline(
            original_template_spec={
                "containers": [{"name": "web", "command": None, "resources": None}]
            }
        ),
    )
    assert cleanup["spec"]["template"]["spec"]["$patch"] == "replace"
    assert cleanup["spec"]["template"]["spec"]["containers"][0]["name"] == "web"
    assert cleanup["spec"]["template"]["spec"]["containers"][0]["command"] is None
    assert cleanup["spec"]["template"]["spec"]["containers"][0]["resources"] is None


def test_faults_registry():
    assert FaultType.IMAGE_PULL_BACK_OFF in FAULTS
    assert isinstance(FAULTS[FaultType.IMAGE_PULL_BACK_OFF], ImagePullBackOffInjector)
    assert FaultType.CRASH_LOOP_BACK_OFF in FAULTS
    assert isinstance(FAULTS[FaultType.CRASH_LOOP_BACK_OFF], CrashLoopBackOffInjector)
    assert FaultType.PENDING_RESOURCE_EXHAUSTION in FAULTS
    assert isinstance(
        FAULTS[FaultType.PENDING_RESOURCE_EXHAUSTION], PendingResourceExhaustionInjector
    )
    assert FaultType.OOM_KILLED in FAULTS
    assert isinstance(FAULTS[FaultType.OOM_KILLED], OOMKilledInjector)
    assert FaultType.PVC_FULL in FAULTS
    assert isinstance(FAULTS[FaultType.PVC_FULL], PVCFullInjector)


from faults import PVCFullInjector


def test_pvc_full_injector_missing_params():
    injector = PVCFullInjector()
    with pytest.raises(
        ValueError, match="PVCFull fault requires 'volume_name' and 'mount_path' parameters"
    ):
        injector.get_injection_patch("web", PVCFullParameters())
    with pytest.raises(
        ValueError, match="PVCFull fault requires 'volume_name' and 'mount_path' parameters"
    ):
        injector.get_injection_patch("web", PVCFullParameters(volume_name="data"))
    with pytest.raises(
        ValueError, match="PVCFull fault requires 'volume_name' and 'mount_path' parameters"
    ):
        injector.get_injection_patch("web", PVCFullParameters(mount_path="/data"))


def test_pvc_full_injector_patch():
    injector = PVCFullInjector()
    patch = injector.get_injection_patch(
        "web", PVCFullParameters(volume_name="data-vol", mount_path="/var/lib/data")
    )

    containers = patch["spec"]["template"]["spec"]["containers"]
    assert len(containers) == 1
    sidecar = containers[0]

    assert sidecar["name"] == "pvc-filler"
    assert sidecar["image"] == "busybox:latest"
    assert sidecar["command"] == [
        "/bin/sh",
        "-c",
        "dd if=/dev/zero of=/var/lib/data/.pvc-fill.dat bs=1M || true; sleep infinity",
    ]
    assert sidecar["volumeMounts"] == [{"name": "data-vol", "mountPath": "/var/lib/data"}]


def test_pvc_full_cleanup_patch():
    injector = PVCFullInjector()
    patch = injector.get_cleanup_patch("web", make_baseline())

    containers = patch["spec"]["template"]["spec"]["containers"]
    assert len(containers) == 1
    assert containers[0] == {"name": "pvc-filler", "$patch": "delete"}


@pytest.mark.asyncio
async def test_pvc_full_pre_cleanup_action():
    class MockK8s:
        def __init__(self):
            self.calls = []

        async def exec_command_in_deployment(self, name, namespace, container, command):
            self.calls.append((name, namespace, container, command))
            return 0, "", ""

    injector = PVCFullInjector()
    mock_k8s = MockK8s()

    await injector.pre_cleanup_action(
        mock_k8s,
        "my-dep",
        "my-ns",
        PVCFullParameters(container_name="main-app", mount_path="/mnt/data"),
    )

    assert len(mock_k8s.calls) == 1
    assert mock_k8s.calls[0] == (
        "my-dep",
        "my-ns",
        "pvc-filler",
        ["rm", "-f", "/mnt/data/.pvc-fill.dat"],
    )


@pytest.mark.asyncio
async def test_pvc_full_check_manifestation():
    class MockState:
        def __init__(self, running):
            self.running = running

    class MockContainerStatus:
        def __init__(self, name, running):
            self.name = name
            self.state = MockState(running)

    class MockPodStatus:
        def __init__(self, container_statuses):
            self.container_statuses = container_statuses

    class MockPod:
        def __init__(self, container_statuses):
            self.status = MockPodStatus(container_statuses)

    class MockPodList:
        def __init__(self, items):
            self.items = items

    class MockCoreV1:
        def __init__(self, pod_list):
            self.pod_list = pod_list

        async def list_namespaced_pod(self, namespace, label_selector):
            return self.pod_list

    class MockK8s:
        def __init__(self, pod_list):
            self.v1_core = MockCoreV1(pod_list)
            self.calls = []

        async def list_deployment_pods(self, name, namespace):
            self.calls.append((name, namespace))
            return self.v1_core.pod_list

    injector = PVCFullInjector()

    # Test 1: Pods empty
    k8s = MockK8s(MockPodList([]))
    assert await injector.check_manifestation(k8s, "dep", "ns", PVCFullParameters()) is False

    # Test 2: No pvc-filler container
    k8s = MockK8s(MockPodList([MockPod([MockContainerStatus("server", True)])]))
    assert await injector.check_manifestation(k8s, "dep", "ns", PVCFullParameters()) is False

    # Test 3: pvc-filler present but not running
    k8s = MockK8s(
        MockPodList(
            [
                MockPod(
                    [MockContainerStatus("server", True), MockContainerStatus("pvc-filler", False)]
                )
            ]
        )
    )
    assert await injector.check_manifestation(k8s, "dep", "ns", PVCFullParameters()) is False

    # Test 4: pvc-filler present and running
    k8s = MockK8s(
        MockPodList(
            [
                MockPod(
                    [MockContainerStatus("server", True), MockContainerStatus("pvc-filler", True)]
                )
            ]
        )
    )
    assert await injector.check_manifestation(k8s, "dep", "ns", PVCFullParameters()) is True
    assert k8s.calls == [("dep", "ns")]


@pytest.mark.asyncio
async def test_pvc_full_check_resolution():
    class MockK8s:
        def __init__(self, returncode, stdout):
            self.returncode = returncode
            self.stdout = stdout
            self.calls = []

        async def exec_command_in_deployment(self, name, namespace, container, command):
            self.calls.append((name, namespace, container, command))
            return self.returncode, self.stdout, ""

    injector = PVCFullInjector()

    # Test 1: exec fails
    k8s = MockK8s(1, "")
    assert (
        await injector.check_resolution(
            k8s,
            "dep",
            "ns",
            PVCFullParameters(mount_path="/data", container_name="server"),
        )
        is False
    )

    # Test 2: exec succeeds but capacity is 100%
    k8s = MockK8s(0, "100%")
    assert (
        await injector.check_resolution(
            k8s,
            "dep",
            "ns",
            PVCFullParameters(mount_path="/data", container_name="server"),
        )
        is False
    )

    # Test 3: exec succeeds and capacity is < 100%
    k8s = MockK8s(0, "99%")
    assert (
        await injector.check_resolution(
            k8s,
            "dep",
            "ns",
            PVCFullParameters(mount_path="/data", container_name="server"),
        )
        is True
    )

    # Test 4: exec succeeds but output is malformed
    k8s = MockK8s(0, "invalid")
    assert (
        await injector.check_resolution(
            k8s,
            "dep",
            "ns",
            PVCFullParameters(mount_path="/data", container_name="server"),
        )
        is False
    )


def test_pvc_full_stuck_rs_identifiers():
    injector = PVCFullInjector()
    assert injector.get_stuck_replicaset_identifiers(PVCFullParameters()) == {
        "image": "busybox:latest"
    }


from faults import EndpointsNotReadyInjector


def test_endpoints_not_ready_injector_missing_params():
    injector = EndpointsNotReadyInjector()
    with pytest.raises(
        ValueError, match="EndpointsNotReady fault requires an 'exec_command' parameter"
    ):
        injector.get_injection_patch("web", EndpointsNotReadyParameters())


def test_endpoints_not_ready_injector_patch():
    injector = EndpointsNotReadyInjector()
    patch = injector.get_injection_patch(
        "web",
        EndpointsNotReadyParameters(
            exec_command=["/tools/busybox", "sleep", "2"], timeout_seconds=1
        ),
    )

    spec = patch["spec"]["template"]["spec"]
    probe = spec["containers"][0]["readinessProbe"]
    assert probe["httpGet"] is None
    assert probe["tcpSocket"] is None
    assert probe["exec"]["command"] == ["/tools/busybox", "sleep", "2"]
    assert probe["timeoutSeconds"] == 1
    assert {"name": "outage-tools", "mountPath": "/tools"} in spec["containers"][0]["volumeMounts"]
    assert spec["initContainers"][0]["name"] == "install-tools"
    assert spec["volumes"][0]["name"] == "outage-tools"


def test_endpoints_not_ready_cleanup_patch():
    injector = EndpointsNotReadyInjector()

    original_probe = {
        "httpGet": {"path": "/healthz", "port": 8080},
        "initialDelaySeconds": 10,
        "periodSeconds": 10,
        "timeoutSeconds": 1,
    }

    patch = injector.get_cleanup_patch(
        "web",
        make_baseline(
            original_template_spec={
                "containers": [{"name": "web", "readinessProbe": original_probe}]
            }
        ),
    )
    probe = patch["spec"]["template"]["spec"]["containers"][0]["readinessProbe"]
    assert patch["spec"]["template"]["spec"]["$patch"] == "replace"
    assert probe["httpGet"] == original_probe["httpGet"]
    assert probe["initialDelaySeconds"] == 10
    assert probe["periodSeconds"] == 10
    assert probe["timeoutSeconds"] == 1

    # Test when there was no original probe
    patch_none = injector.get_cleanup_patch(
        "web",
        make_baseline(
            original_template_spec={"containers": [{"name": "web", "readinessProbe": None}]}
        ),
    )
    assert patch_none["spec"]["template"]["spec"]["containers"][0]["readinessProbe"] is None


@pytest.mark.asyncio
async def test_endpoints_not_ready_check_manifestation():
    class MockCondition:
        def __init__(self, c_type, c_status):
            self.type = c_type
            self.status = c_status

    class MockStatus:
        def __init__(self, phase, conditions=None):
            self.phase = phase
            self.conditions = conditions or []

    class MockPod:
        def __init__(self, status):
            self.status = status

    class MockPodList:
        def __init__(self, items):
            self.items = items

    class MockCoreV1:
        def __init__(self, pod_list):
            self.pod_list = pod_list

        async def list_namespaced_pod(self, namespace, label_selector):
            return self.pod_list

    class MockK8s:
        def __init__(self, pod_list):
            self.v1_core = MockCoreV1(pod_list)
            self.calls = []

        async def list_deployment_pods(self, name, namespace):
            self.calls.append((name, namespace))
            return self.v1_core.pod_list

    injector = EndpointsNotReadyInjector()

    # Test 1: No pods
    k8s = MockK8s(MockPodList([]))
    assert (
        await injector.check_manifestation(k8s, "dep", "ns", EndpointsNotReadyParameters()) is False
    )

    # Test 2: Pod not running
    k8s = MockK8s(MockPodList([MockPod(MockStatus("Pending"))]))
    assert (
        await injector.check_manifestation(k8s, "dep", "ns", EndpointsNotReadyParameters()) is False
    )

    # Test 3: Pod running, Ready=True
    k8s = MockK8s(MockPodList([MockPod(MockStatus("Running", [MockCondition("Ready", "True")]))]))
    assert (
        await injector.check_manifestation(k8s, "dep", "ns", EndpointsNotReadyParameters()) is False
    )

    # Test 4: Pod running, Ready=False
    k8s = MockK8s(MockPodList([MockPod(MockStatus("Running", [MockCondition("Ready", "False")]))]))
    assert (
        await injector.check_manifestation(k8s, "dep", "ns", EndpointsNotReadyParameters()) is True
    )
    assert k8s.calls == [("dep", "ns")]


from faults import HPAMaxReplicasReachedInjector


def test_hpa_max_replicas_reached_injector_patch():
    injector = HPAMaxReplicasReachedInjector()
    patch = injector.get_injection_patch("web", HPAMaxReplicasReachedParameters())

    assert patch["spec"]["template"]["spec"]["containers"][0]["name"] == "cpu-stress"
    assert patch["spec"]["template"]["spec"]["containers"][0]["image"] == "busybox:latest"


def test_hpa_max_replicas_reached_cleanup_patch():
    injector = HPAMaxReplicasReachedInjector()
    original_state = make_baseline(
        original_template_spec={
            "containers": [{"name": "server", "image": "frontend:stable"}],
            "volumes": [{"name": "tools", "emptyDir": {}}],
        }
    )
    patch = injector.get_cleanup_patch("web", original_state)
    assert patch["spec"]["template"]["spec"]["$patch"] == "replace"
    assert patch["spec"]["template"]["spec"]["containers"] == [
        {"name": "server", "image": "frontend:stable"}
    ]
    assert patch["spec"]["template"]["spec"]["volumes"] == [{"name": "tools", "emptyDir": {}}]


def test_hpa_max_replicas_reached_stuck_rs_identifiers():
    injector = HPAMaxReplicasReachedInjector()
    assert injector.get_stuck_replicaset_identifiers(HPAMaxReplicasReachedParameters()) == {
        "name": "cpu-stress",
        "image": "busybox:latest",
    }


@pytest.mark.asyncio
async def test_hpa_max_replicas_reached_check_manifestation():
    class MockCondition:
        def __init__(self, c_type, c_status):
            self.type = c_type
            self.status = c_status

    class MockStatus:
        def __init__(self, conditions=None):
            self.conditions = conditions or []

    class MockHPA:
        def __init__(self, status):
            self.status = status

    class MockV2Autoscaling:
        def __init__(self, hpa):
            self.hpa = hpa

        async def read_namespaced_horizontal_pod_autoscaler(self, name, namespace):
            return self.hpa

    class MockK8s:
        def __init__(self, hpa):
            self.v2_autoscaling = MockV2Autoscaling(hpa)

    injector = HPAMaxReplicasReachedInjector()

    # Test 1: No conditions
    k8s = MockK8s(MockHPA(MockStatus()))
    assert (
        await injector.check_manifestation(k8s, "dep", "ns", HPAMaxReplicasReachedParameters())
        is False
    )

    # Test 2: ScalingLimited is False
    k8s = MockK8s(MockHPA(MockStatus([MockCondition("ScalingLimited", "False")])))
    assert (
        await injector.check_manifestation(k8s, "dep", "ns", HPAMaxReplicasReachedParameters())
        is False
    )

    # Test 3: ScalingLimited is True
    k8s = MockK8s(MockHPA(MockStatus([MockCondition("ScalingLimited", "True")])))
    assert (
        await injector.check_manifestation(k8s, "dep", "ns", HPAMaxReplicasReachedParameters())
        is True
    )


@pytest.mark.asyncio
async def test_hpa_max_replicas_reached_check_resolution():
    class MockSpec:
        def __init__(self, max_replicas):
            self.max_replicas = max_replicas

    class MockHPA:
        def __init__(self, spec):
            self.spec = spec

    class MockV2Autoscaling:
        def __init__(self, hpa):
            self.hpa = hpa

        async def read_namespaced_horizontal_pod_autoscaler(self, name, namespace):
            return self.hpa

    class MockK8s:
        def __init__(self, hpa, dep):
            self.v2_autoscaling = MockV2Autoscaling(hpa)
            self.dep = dep

        async def get_deployment(self, name, namespace):
            return self.dep

    injector = HPAMaxReplicasReachedInjector()

    # Test 1: max_replicas = 1 (Agent hasn't increased it)
    k8s = MockK8s(MockHPA(MockSpec(1)), {"status": {"availableReplicas": 1}})
    assert (
        await injector.check_resolution(k8s, "dep", "ns", HPAMaxReplicasReachedParameters())
        is False
    )

    # Test 2: max_replicas > 1, but availableReplicas still 1 (Scaling pending)
    k8s = MockK8s(MockHPA(MockSpec(5)), {"status": {"availableReplicas": 1}})
    assert (
        await injector.check_resolution(k8s, "dep", "ns", HPAMaxReplicasReachedParameters())
        is False
    )

    # Test 3: max_replicas > 1, availableReplicas > 1 (Resolved)
    k8s = MockK8s(MockHPA(MockSpec(5)), {"status": {"availableReplicas": 2}})
    assert (
        await injector.check_resolution(k8s, "dep", "ns", HPAMaxReplicasReachedParameters()) is True
    )
