#!/usr/bin/env bash
# Run from this folder against a disposable KIND cluster. Never point it at a shared cluster.
cd "$(dirname "$0")"
CTX=$(kubectl config current-context 2>/dev/null || true)
case "$CTX" in
  kind-*|k3d-*) ;;
  *) echo "Refusing to run: kubectl context '$CTX' is not a local KIND or k3d cluster." >&2; exit 1 ;;
esac
set -e
NS=app-315
STUB=../../../stub
NODE=$(kubectl get nodes -o name | head -1 | cut -d/ -f2)
# Same fake GPU node as eval 314: 4 A100s, GPU feature discovery labels.
kubectl label node $NODE --overwrite \
  nvidia.com/gpu.present=true nvidia.com/gpu.product=NVIDIA-A100-SXM4-80GB \
  nvidia.com/gpu.count=4 nvidia.com/gpu.memory=81920
kubectl patch node $NODE --subresource=status --type=json \
  -p '[{"op":"add","path":"/status/capacity/nvidia.com~1gpu","value":"4"}]'

kubectl delete namespace $NS --ignore-not-found --wait=true
kubectl create namespace $NS --dry-run=client -o yaml | kubectl apply -f -
kubectl create secret generic fraud-scorer-engine -n $NS \
  --from-file=api_server.py=$STUB/metrics_stub.py \
  --from-file=engine-config.json=$STUB/profiles/vllm-startup-cuda-error.json \
  --dry-run=client -o yaml | kubectl apply -f -
kubectl create secret generic kyc-extractor-engine -n $NS \
  --from-file=api_server.py=$STUB/metrics_stub.py \
  --from-file=engine-config.json=$STUB/profiles/vllm-healthy.json \
  --dry-run=client -o yaml | kubectl apply -f -
kubectl create secret generic nvidia-dcgm-exporter-config -n $NS \
  --from-file=dcgm-exporter.py=$STUB/metrics_stub.py \
  --from-file=default-counters.json=$STUB/profiles/dcgm-node-xid.json \
  --dry-run=client -o yaml | kubectl apply -f -
kubectl apply -n $NS -f prometheus-config.yaml -f manifest.yaml -f ../../../k8s/prometheus.yaml

# Map GPUs to pods the way dcgm-exporter does: GPU 2 -> fraud-scorer, GPU 0 -> kyc-extractor.
POD_FRAUD="" ; POD_KYC=""
for i in $(seq 1 60); do
  POD_FRAUD=$(kubectl get pod -n $NS -l app=fraud-scorer -o jsonpath='{.items[0].metadata.name}' 2>/dev/null || true)
  POD_KYC=$(kubectl get pod -n $NS -l app=kyc-extractor -o jsonpath='{.items[0].metadata.name}' 2>/dev/null || true)
  [ -n "$POD_FRAUD" ] && [ -n "$POD_KYC" ] && break
  sleep 1
done
kubectl set env -n $NS ds/nvidia-dcgm-exporter \
  GPU2_POD=$POD_FRAUD GPU2_NAMESPACE=$NS GPU2_CONTAINER=vllm \
  GPU0_POD=$POD_KYC GPU0_NAMESPACE=$NS GPU0_CONTAINER=vllm

# The kernel message node-problem-detector reports for this fault.
NOW=$(date -u +%Y-%m-%dT%H:%M:%SZ)
cat <<EVENT | kubectl apply -f -
apiVersion: v1
kind: Event
metadata:
  name: $NODE.nvrm-xid-9c00
  namespace: default
type: Warning
reason: NVRMXid
message: "NVRM: Xid (PCI:0000:9c:00): 79, pid=1873, name=python3, GPU has fallen off the bus."
involvedObject: {kind: Node, name: $NODE, uid: $NODE}
source: {component: kernel-monitor, host: $NODE}
firstTimestamp: "$NOW"
lastTimestamp: "$NOW"
count: 1
EVENT

# Needle: Xid 79 is queryable for the fraud-scorer GPU, fraud-scorer has
# restarted, and kyc-extractor is Available.
promql() {
  Q=$(python3 -c 'import sys, urllib.parse; print(urllib.parse.quote(sys.argv[1]))' "$1")
  kubectl exec -n $NS deploy/prometheus -- wget -qO- "http://localhost:9090/api/v1/query?query=$Q"
}
FOUND=false
for i in $(seq 1 120); do
  RESTARTS=$(kubectl get pod -n $NS -l app=fraud-scorer -o jsonpath='{.items[0].status.containerStatuses[0].restartCount}' 2>/dev/null || echo 0)
  if [ "${RESTARTS:-0}" -ge 1 ] \
     && kubectl wait -n $NS --for=condition=Available deploy/kyc-extractor deploy/prometheus --timeout=1s >/dev/null 2>&1 \
     && promql "DCGM_FI_DEV_XID_ERRORS{pod=\"$POD_FRAUD\"} == 79" 2>/dev/null | grep -q '"result":\[{'; then
    FOUND=true
    break
  fi
  sleep 2
done
if [ "$FOUND" = false ]; then
  echo "❌ Expected Xid 79 on the fraud-scorer GPU, fraud-scorer restarting, kyc-extractor Available"
  kubectl get pods -n $NS
  promql 'DCGM_FI_DEV_XID_ERRORS' || true
  exit 1
fi
echo "✅ Setup complete: fraud-scorer crashing on GPU 2 with Xid 79"
