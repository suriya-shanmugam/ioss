from graph import merge_worker_memory
from langchain_core.messages import AIMessage
from nodes import _build_worker_input, _build_worker_memory, _parse_worker_report

from models import EvidenceItem, ToolUseRecord, WorkerMemory, WorkerReport, WorkerReportEnvelope


def test_merge_worker_memory_updates_summary_and_dedupes_entries():
    existing = {
        "log": {
            "summary": "Initial log finding",
            "confidence": "low",
            "evidence": [{"source": "query_loki_logs", "detail": "found timeout"}],
            "tools_used": [{"tool_name": "query_loki_logs", "args": {"limit": 5}}],
        }
    }
    new = {
        "log": {
            "summary": "Refined log finding",
            "confidence": "high",
            "evidence": [
                {"source": "query_loki_logs", "detail": "found timeout"},
                {"source": "query_loki_logs", "detail": "found db refusal"},
            ],
            "tools_used": [
                {"tool_name": "query_loki_logs", "args": {"limit": 5}},
                {"tool_name": "query_loki_logs", "args": {"limit": 20, "filter": "db"}},
            ],
        }
    }

    merged = merge_worker_memory(existing, new)

    assert merged["log"]["summary"] == "Refined log finding"
    assert merged["log"]["confidence"] == "high"
    assert merged["log"]["evidence"] == [
        {"source": "query_loki_logs", "detail": "found timeout"},
        {"source": "query_loki_logs", "detail": "found db refusal"},
    ]
    assert merged["log"]["tools_used"] == [
        {"tool_name": "query_loki_logs", "args": {"limit": 5}},
        {"tool_name": "query_loki_logs", "args": {"limit": 20, "filter": "db"}},
    ]


def test_build_worker_input_includes_prior_memory_json():
    memory = WorkerMemory(
        summary="Previous Kubernetes finding",
        confidence="medium",
        evidence=[EvidenceItem(source="pods_get", detail="pod restarted 4 times")],
        tools_used=[ToolUseRecord(tool_name="pods_get", args={"namespace": "default"})],
    )

    content = _build_worker_input("Inspect the deployment", memory)

    assert content.startswith("Inspect the deployment")
    assert "PRIOR_WORKER_MEMORY_JSON" in content
    assert "Previous Kubernetes finding" in content
    assert '"tool_name": "pods_get"' in content


def test_build_worker_memory_uses_latest_report_and_current_turn_tools():
    report = WorkerReport(
        summary="Metrics show CPU saturation",
        confidence="medium",
        status="conclusive",
        evidence=[EvidenceItem(source="query_prometheus", detail="cpu usage above 95%")],
    )
    final_messages = [
        AIMessage(
            content="tool call",
            tool_calls=[
                {
                    "id": "call-query-prometheus-1",
                    "name": "query_prometheus",
                    "args": {"expr": "rate(cpu[5m])"},
                }
            ],
        )
    ]

    memory = _build_worker_memory(worker_report=report, final_messages=final_messages)

    assert memory.summary == "Metrics show CPU saturation"
    assert memory.confidence == "medium"
    assert memory.evidence == [
        EvidenceItem(source="query_prometheus", detail="cpu usage above 95%")
    ]
    assert memory.tools_used == [
        ToolUseRecord(tool_name="query_prometheus", args={"expr": "rate(cpu[5m])"})
    ]


def test_parse_worker_report_marks_invalid_json_as_invalid():
    envelope = _parse_worker_report("LogAgent", "not-json")

    assert envelope == WorkerReportEnvelope(
        valid=False,
        report=WorkerReport(
            summary="not-json",
            evidence=[],
            confidence="low",
            status="inconclusive",
        ),
    )
