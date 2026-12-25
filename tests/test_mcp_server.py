"""MCP server tests: tool list, safety hints and each tool by name. No Prometheus needed."""

import json

import anyio
import pytest

pytest.importorskip("mcp")

from reliagent import mcp_server

TOOLS = {"readiness_check", "diagnose_inference", "signal_snapshot", "list_workloads"}

# The idle-GPU case from the engine tests: a long queue on a mostly idle GPU.
QUEUE_IDLE_GPU = {
    "vllm:num_requests_waiting": 212,
    "vllm:num_requests_running": 8,
    "DCGM_FI_DEV_GPU_UTIL": 12,
}


POD = "summarizer-7b9c5d8f4-h6r2m"


class FakeReader:
    """Scalars by metric name; one model server pod on GPU 0 for topology."""

    def __init__(self, values):
        self.values = values

    def query(self, promql):
        for metric, value in self.values.items():
            if metric in promql:
                return value
        return None

    def series(self, promql):
        if "vllm:num_requests_running" in promql:
            return [({"namespace": "llm", "pod": POD, "model_name": "m"}, 1)]
        if "DCGM_FI_DEV_GPU_UTIL" in promql:
            return [({"namespace": "llm", "pod": POD, "gpu": "0", "UUID": "GPU-1", "Hostname": "node-a"}, 12)]
        return []


@pytest.fixture
def server(monkeypatch):
    monkeypatch.setattr(mcp_server, "_reader", lambda time=None: FakeReader(QUEUE_IDLE_GPU))
    return mcp_server.build()


def call(server, name, **arguments):
    result = anyio.run(server.call_tool, name, arguments)
    assert not result.is_error, result.content
    return json.loads(result.content[0].text)


def test_tools_are_declared_read_only_with_all_four_hints(server):
    tools = anyio.run(server.list_tools)
    assert {t.name for t in tools} == TOOLS
    for tool in tools:
        hints = tool.annotations
        assert hints.read_only_hint is True, tool.name
        assert hints.destructive_hint is False, tool.name
        assert hints.idempotent_hint is True, tool.name
        assert hints.open_world_hint is False, tool.name


def test_readiness_check_reports_present_signals(server):
    out = call(server, "readiness_check", selector='namespace="llm"')
    assert "inference.queue_waiting" in json.dumps(out)


def test_diagnose_inference_finds_queue_with_idle_gpu(server):
    out = call(server, "diagnose_inference", selector='namespace="llm"')
    assert "cross.queue_with_idle_gpu" in json.dumps(out)


def test_signal_snapshot_returns_values_and_sources(server):
    out = call(server, "signal_snapshot")
    assert out["inference.queue_waiting"] == {"signal": "inference.queue_waiting", "value": 212, "source": "vllm"}


def test_list_workloads_maps_pod_to_gpu_and_node(server):
    out = call(server, "list_workloads", selector='namespace="llm"')
    (w,) = out["workloads"]
    assert (w["pod"], w["node"], w["engine"]) == (POD, "node-a", "vllm")
    assert [g["index"] for g in w["gpus"]] == ["0"]


def test_diagnose_inference_by_workload_scopes_findings_to_one_pod(server):
    out = call(server, "diagnose_inference", selector='namespace="llm"', by_workload=True)
    (w,) = out["workloads"]
    assert w["pod"] == POD
    assert "cross.queue_with_idle_gpu" in json.dumps(w["findings"])


def test_tools_take_no_backend_url_from_the_agent(server):
    for tool in anyio.run(server.list_tools):
        assert "prometheus_url" not in tool.input_schema.get("properties", {}), tool.name


def test_backend_url_comes_from_the_environment(monkeypatch):
    monkeypatch.setenv("RELIAGENT_PROMETHEUS_URL", "http://prometheus.monitoring:9090")
    assert mcp_server._reader().base_url == "http://prometheus.monitoring:9090"


def test_time_argument_evaluates_at_a_past_moment(monkeypatch):
    monkeypatch.setenv("RELIAGENT_PROMETHEUS_URL", "http://prometheus:9090")
    assert mcp_server._reader("2026-12-20T10:00:00Z").at == 1797760800.0
    assert mcp_server._reader().at is None
