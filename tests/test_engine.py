"""Engine tests with a fake reader. No Prometheus needed."""

from reliagent.catalog import load_rules, load_signals
from reliagent.engine import collect, evaluate, readiness


class FakeReader:
    """Answers a query if it contains a known metric name."""

    def __init__(self, values: dict[str, float]):
        self.values = values

    def query(self, promql: str):
        for metric, value in self.values.items():
            if metric in promql:
                return value
        return None


def run(values):
    snap = collect(FakeReader(values))
    return snap, {f.rule: f for f in evaluate(snap)}


def test_catalog_and_rules_reference_known_signals():
    signals = load_signals()
    for rule in load_rules():
        assert rule.signals <= signals.keys(), f"{rule.id} uses an unknown signal"


def test_healthy_server_has_no_findings():
    _, found = run({
        "vllm:num_requests_waiting": 0,
        "vllm:time_to_first_token_seconds": 0.3,
        "vllm:kv_cache_usage_perc": 0.4,
        "DCGM_FI_DEV_GPU_UTIL": 70,
        "DCGM_FI_DEV_XID_ERRORS": 0,
    })
    assert found == {}


def test_queue_saturation_fires_with_evidence():
    _, found = run({
        "vllm:num_requests_waiting": 200,
        "vllm:time_to_first_token_seconds": 37,
        "DCGM_FI_DEV_GPU_UTIL": 95,
    })
    f = found["inference.queue_saturation"]
    assert f.evidence["inference.queue_waiting"] == 200
    assert "cross.queue_with_idle_gpu" not in found


def test_queue_with_idle_gpu_points_off_the_gpu():
    _, found = run({"vllm:num_requests_waiting": 50, "DCGM_FI_DEV_GPU_UTIL": 12})
    assert "cross.queue_with_idle_gpu" in found


def test_xid_code_appears_in_explanation():
    _, found = run({"DCGM_FI_DEV_XID_ERRORS": 79})
    assert "Xid 79" in found["gpu.xid_error"].explanation


def test_legacy_vllm_metric_is_used_when_new_one_is_missing():
    snap, _ = run({"vllm:gpu_cache_usage_perc": 0.95})
    assert snap["inference.kv_cache_usage"].source == "vllm-legacy"


def test_readiness_reports_missing_signals_and_blocked_rules():
    snap = collect(FakeReader({"vllm:num_requests_waiting": 3}))
    r = readiness(snap)
    assert "inference.queue_waiting" in r["signals_found"]
    assert "gpu.last_xid" in r["signals_missing"]
    blocked = {b["rule"] for b in r["rules_blocked"]}
    assert "gpu.xid_error" in blocked


def test_catalog_has_no_unverified_metric_names():
    from importlib.resources import files

    text = files("reliagent.catalog").joinpath("signals.yaml").read_text()
    entries = [line for line in text.splitlines() if not line.lstrip().startswith("#")]
    assert not any("# verify" in line for line in entries), "check new names upstream, then list them in docs/metric-sources.md"


def test_prometheus_reader_sends_evaluation_time(monkeypatch):
    import io
    import json
    import urllib.parse

    from reliagent.readers import prometheus

    seen = {}

    def fake_urlopen(req, timeout):
        seen.update(urllib.parse.parse_qs(urllib.parse.urlsplit(req.full_url).query))
        body = {"status": "success", "data": {"result": [{"value": [0, "7"]}]}}
        return io.BytesIO(json.dumps(body).encode())

    monkeypatch.setattr(prometheus.urllib.request, "urlopen", fake_urlopen)
    assert prometheus.PrometheusReader("http://p", at=1766000000).query("up") == 7.0
    assert seen["time"] == ["1766000000.000"]
    seen.clear()
    prometheus.PrometheusReader("http://p").query("up")
    assert "time" not in seen


def test_cpu_throttling_names_the_cause_only_when_throttled():
    starved = {
        "vllm:num_requests_waiting": 207,
        "vllm:num_requests_running": 12,
        "DCGM_FI_DEV_GPU_UTIL": 12,
        "container_cpu_cfs_throttled_periods_total": 0.666,
    }
    _, found = run(starved)
    assert "cross.cpu_starved_inference" in found
    assert "67% of scheduling periods" in found["cross.cpu_starved_inference"].explanation

    _, found = run({**starved, "container_cpu_cfs_throttled_periods_total": 0.01})
    assert "cross.cpu_starved_inference" not in found
    assert "cross.queue_with_idle_gpu" in found
