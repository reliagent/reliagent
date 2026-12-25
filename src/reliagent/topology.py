"""Request topology: which model servers exist, and which GPUs and node each uses.

A workload is one model server pod. It is found from inference metrics (the
server is running) or from GPU metrics (a GPU is assigned to the pod, even
if the server crashed before it could serve metrics). GPU exporters label
each GPU with the pod that holds it, which gives the pod to GPU link.

diagnose_workloads() then runs every rule once per workload, so a finding
names one model server and its GPUs instead of a whole namespace.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field

from reliagent.engine import diagnose
from reliagent.readers import Reader

# Each query returns one series per workload. $SEL is the caller's selector.
WORKLOAD_QUERIES = [
    ("vllm", 'count by (namespace, pod, model_name) (vllm:num_requests_running{pod!="",$SEL})'),
    ("sglang", 'count by (namespace, pod, model_name) (sglang:num_running_reqs{pod!="",$SEL})'),
]
GPU_QUERIES = [
    ("dcgm", 'max by (namespace, pod, gpu, UUID, pci_bus_id, Hostname, modelName) (DCGM_FI_DEV_GPU_UTIL{pod!="",$SEL})'),
]
# kube-state-metrics gives the node of every pod, GPU or not.
NODE_QUERY = 'max by (namespace, pod, node) (kube_pod_info{pod!="",$SEL})'


@dataclass
class GPU:
    index: str
    uuid: str | None
    pci_bus_id: str | None
    model: str | None
    node: str | None
    source: str


@dataclass
class Workload:
    namespace: str
    pod: str
    engine: str | None = None  # None when only GPU metrics saw the pod
    model: str | None = None
    node: str | None = None
    gpus: list[GPU] = field(default_factory=list)

    @property
    def selector(self) -> str:
        pod = f'pod="{_escape(self.pod)}"'
        return f'namespace="{_escape(self.namespace)}",{pod}' if self.namespace else pod


def discover(reader: Reader, selector: str = "") -> list[Workload]:
    """Every model server pod the selector matches, with its GPUs and node."""
    found: dict[tuple[str, str], Workload] = {}

    def get(labels: dict[str, str]) -> Workload:
        key = (labels.get("namespace", ""), labels["pod"])
        return found.setdefault(key, Workload(namespace=key[0], pod=key[1]))

    for engine, query in WORKLOAD_QUERIES:
        for labels, _ in reader.series(query.replace("$SEL", selector)):
            w = get(labels)
            w.engine = w.engine or engine
            w.model = w.model or labels.get("model_name")

    for source, query in GPU_QUERIES:
        for labels, _ in reader.series(query.replace("$SEL", selector)):
            w = get(labels)
            w.gpus.append(
                GPU(
                    index=labels.get("gpu", ""),
                    uuid=labels.get("UUID"),
                    pci_bus_id=labels.get("pci_bus_id"),
                    model=labels.get("modelName"),
                    node=labels.get("Hostname"),
                    source=source,
                )
            )

    nodes = {(lb.get("namespace", ""), lb["pod"]): lb.get("node") for lb, _ in reader.series(NODE_QUERY.replace("$SEL", selector))}
    for key, w in found.items():
        w.gpus.sort(key=lambda g: (g.node or "", g.index))
        w.node = nodes.get(key) or next((g.node for g in w.gpus if g.node), None)

    return sorted(found.values(), key=lambda w: (w.namespace, w.pod))


def diagnose_workloads(reader: Reader, selector: str = "") -> dict:
    """Run every rule once per workload. Each finding belongs to one model server."""
    out = []
    for w in discover(reader, selector):
        result = diagnose(reader, w.selector)
        out.append(
            {
                "namespace": w.namespace,
                "pod": w.pod,
                "engine": w.engine,
                "model": w.model,
                "node": w.node,
                "gpus": [asdict(g) for g in w.gpus],
                "findings": result["findings"],
            }
        )
    return {"selector": selector, "workloads": out}


def _escape(value: str) -> str:
    return value.replace("\\", "\\\\").replace('"', '\\"')
