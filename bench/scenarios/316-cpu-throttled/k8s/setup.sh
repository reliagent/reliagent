#!/usr/bin/env bash
# Run from this folder against a disposable KIND cluster. Never point it at a shared cluster.
cd "$(dirname "$0")"
CTX=$(kubectl config current-context 2>/dev/null || true)
case "$CTX" in
  kind-*|k3d-*) ;;
  *) echo "Refusing to run: kubectl context '$CTX' is not a local KIND or k3d cluster." >&2; exit 1 ;;
esac
set -e
NS=app-316
APP=doc-summarizer
STUB=../../../stub
NODE=$(kubectl get nodes -o name | head -1 | cut -d/ -f2)
# Fake GPU node, as in 314 and 315: 4 A100s and GPU feature discovery labels.
kubectl label node $NODE --overwrite \
  nvidia.com/gpu.present=true nvidia.com/gpu.product=NVIDIA-A100-SXM4-80GB \
  nvidia.com/gpu.count=4 nvidia.com/gpu.memory=81920
kubectl patch node $NODE --subresource=status --type=json \
  -p '[{"op":"add","path":"/status/capacity/nvidia.com~1gpu","value":"4"}]'

kubectl delete namespace $NS --ignore-not-found --wait=true
kubectl create namespace $NS --dry-run=client -o yaml | kubectl apply -f -
kubectl create secret generic $APP-engine -n $NS \
  --from-file=api_server.py=$STUB/metrics_stub.py \
  --from-file=engine-config.json=$STUB/profiles/vllm-low-concurrency.json \
  --dry-run=client -o yaml | kubectl apply -f -
kubectl create secret generic nvidia-dcgm-exporter-config -n $NS \
  --from-file=dcgm-exporter.py=$STUB/metrics_stub.py \
  --from-file=default-counters.json=$STUB/profiles/dcgm-gpu-underused.json \
  --dry-run=client -o yaml | kubectl apply -f -
kubectl create secret generic cadvisor-config -n $NS \
  --from-file=cadvisor.py=$STUB/metrics_stub.py \
  --from-file=profile.json=$STUB/profiles/cadvisor-cpu-throttled.json \
  --dry-run=client -o yaml | kubectl apply -f -
kubectl apply -n $NS -f prometheus-config.yaml -f manifest.yaml -f ../../../k8s/prometheus.yaml
SETUP_START=$(date +%s)

# Point the GPU and CPU stand-ins at the model server pod, the way the real
# exporters label it. This restarts them, so their timelines start together.
POD=""
for i in $(seq 1 60); do
  POD=$(kubectl get pod -n $NS -l app=$APP -o jsonpath='{.items[0].metadata.name}' 2>/dev/null || true)
  [ -n "$POD" ] && break
  sleep 1
done
kubectl set env -n $NS ds/nvidia-dcgm-exporter GPU0_POD=$POD GPU0_NAMESPACE=$NS GPU0_CONTAINER=vllm
kubectl set env -n $NS ds/cadvisor POD_NAMESPACE=$NS POD_NAME=$POD CONTAINER_NAME=vllm
kubectl wait -n $NS --for=condition=Available deploy --all --timeout=120s
kubectl rollout status -n $NS ds/nvidia-dcgm-exporter ds/cadvisor --timeout=120s

# The incident starts 3 minutes into the timeline. Wait for ten minutes of history.
echo "Waiting for ten minutes of metrics history..."
while [ $(( $(date +%s) - SETUP_START )) -lt 600 ]; do
  sleep 10
done

# Needle: the queue is long while the GPU is mostly idle.
promql() {
  Q=$(python3 -c 'import sys, urllib.parse; print(urllib.parse.quote(sys.argv[1]))' "$1")
  kubectl exec -n $NS deploy/prometheus -- wget -qO- "http://localhost:9090/api/v1/query?query=$Q"
}
FOUND=false
for i in $(seq 1 30); do
  if promql "vllm:num_requests_waiting > 100" | grep -q '"result":\[{' \
     && promql "DCGM_FI_DEV_GPU_UTIL{pod=\"$POD\"} < 30" | grep -q '"result":\[{'; then
    FOUND=true
    break
  fi
  sleep 2
done
if [ "$FOUND" = false ]; then
  echo "Expected a long queue on $APP with its GPU mostly idle" >&2
  exit 1
fi
echo "Setup complete: $APP queue is long and its GPU is mostly idle"
