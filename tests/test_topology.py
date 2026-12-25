"""Topology tests: pods found from inference or GPU metrics, joined to GPUs and nodes."""

from reliagent.topology import Workload, diagnose_workloads, discover

NS = "app-315"
FRAUD = "fraud-scorer-6f8d9c7b54-k2x9p"
KYC = "kyc-extractor-5c7b8d9f66-m4q7t"


def gpu(pod, index, pci):
    return {"namespace": NS, "pod": pod, "gpu": index, "UUID": f"GPU-{index}", "pci_bus_id": pci,
            "Hostname": "gpu-node-1", "modelName": "NVIDIA A100-SXM4-80GB"}


class TopologyReader:
    """kyc-extractor serves metrics on GPU 0. fraud-scorer crashed: only its GPU 2 is visible."""

    def __init__(self, with_kube_state=False):
        self.with_kube_state = with_kube_state
        self.queries = []

    def series(self, promql):
        self.queries.append(promql)
        if "vllm:num_requests_running" in promql:
            return [({"namespace": NS, "pod": KYC, "model_name": "kyc-qwen25-7b"}, 1)]
        if "DCGM_FI_DEV_GPU_UTIL" in promql:
            return [(gpu(FRAUD, "2", "00000000:9C:00.0"), 0), (gpu(KYC, "0", "00000000:07:00.0"), 63)]
        if "kube_pod_info" in promql and self.with_kube_state:
            return [({"namespace": NS, "pod": FRAUD, "node": "worker-7"}, 1)]
        return []

    def query(self, promql):
        xid = 'pod="' + FRAUD + '"' in promql and "DCGM_FI_DEV_XID_ERRORS" in promql
        return 79.0 if xid else None


def test_discover_finds_running_and_crashed_pods_with_their_gpus():
    workloads = {w.pod: w for w in discover(TopologyReader(), f'namespace="{NS}"')}
    assert set(workloads) == {FRAUD, KYC}
    assert workloads[KYC].engine == "vllm" and workloads[KYC].model == "kyc-qwen25-7b"
    assert workloads[FRAUD].engine is None  # seen only through its GPU
    assert [(g.index, g.pci_bus_id) for g in workloads[FRAUD].gpus] == [("2", "00000000:9C:00.0")]
    assert workloads[FRAUD].node == "gpu-node-1"  # from the GPU exporter


def test_kube_state_metrics_node_wins_over_gpu_hostname():
    workloads = {w.pod: w for w in discover(TopologyReader(with_kube_state=True))}
    assert workloads[FRAUD].node == "worker-7"
    assert workloads[KYC].node == "gpu-node-1"


def test_diagnose_workloads_scopes_each_finding_to_its_pod():
    out = {w["pod"]: w for w in diagnose_workloads(TopologyReader(), f'namespace="{NS}"')["workloads"]}
    assert [f["rule"] for f in out[FRAUD]["findings"]] == ["gpu.xid_error"]
    assert out[KYC]["findings"] == []
    assert out[FRAUD]["gpus"][0]["index"] == "2"


def test_selector_quotes_and_escapes_label_values():
    assert Workload(namespace="ns", pod='a"b').selector == 'namespace="ns",pod="a\\"b"'
    assert Workload(namespace="", pod="p").selector == 'pod="p"'
