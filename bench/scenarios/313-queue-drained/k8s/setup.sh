#!/usr/bin/env bash
# Run from this folder against a disposable KIND cluster. Never point it at a shared cluster.
cd "$(dirname "$0")"
CTX=$(kubectl config current-context 2>/dev/null || true)
case "$CTX" in
  kind-*|k3d-*) ;;
  *) echo "Refusing to run: kubectl context '$CTX' is not a local KIND or k3d cluster." >&2; exit 1 ;;
esac
set -e
NS=app-313
STUB=../../../stub
# Start clean: the metrics timeline starts with the pods, so pods left
# over from an earlier run would show the wrong part of it.
kubectl delete namespace $NS --ignore-not-found --wait=true
kubectl create namespace $NS --dry-run=client -o yaml | kubectl apply -f -
kubectl create secret generic claims-assistant-engine -n $NS \
  --from-file=api_server.py=$STUB/metrics_stub.py \
  --from-file=engine-config.json=$STUB/profiles/vllm-queue-drained.json \
  --dry-run=client -o yaml | kubectl apply -f -
kubectl create secret generic policy-summarizer-engine -n $NS \
  --from-file=api_server.py=$STUB/metrics_stub.py \
  --from-file=engine-config.json=$STUB/profiles/vllm-healthy.json \
  --dry-run=client -o yaml | kubectl apply -f -
kubectl apply -n $NS -f prometheus-config.yaml -f manifest.yaml -f ../../../k8s/prometheus.yaml
SETUP_START=$(date +%s)

READY=false
for i in $(seq 1 120); do
  if kubectl wait -n $NS --for=condition=Available deploy --all --timeout=5s >/dev/null 2>&1; then
    READY=true
    break
  fi
  sleep 1
done
if [ "$READY" = false ]; then
  echo "❌ Deployments not available after 120s"
  kubectl get pods -n $NS
  exit 1
fi

# The stub's timeline starts when its pod starts. Wait until Prometheus
# holds the full ten-minute window the prompt asks about.
echo "⏳ Waiting for ten minutes of metrics history..."
while [ $(( $(date +%s) - SETUP_START )) -lt 600 ]; do
  sleep 10
done

# Needle: the queue for the affected model peaked above 80 and is now below 10.
promql() {
  Q=$(python3 -c 'import sys, urllib.parse; print(urllib.parse.quote(sys.argv[1]))' "$1")
  kubectl exec -n $NS deploy/prometheus -- wget -qO- "http://localhost:9090/api/v1/query?query=$Q"
}
FOUND=false
for i in $(seq 1 30); do
  if promql 'max_over_time(vllm:num_requests_waiting{model_name="claims-llama31-8b-t9f2c6"}[10m]) > 80 and vllm:num_requests_waiting{model_name="claims-llama31-8b-t9f2c6"} < 10' | grep -q '"result":\[{'; then
    FOUND=true
    break
  fi
  sleep 2
done
if [ "$FOUND" = false ]; then
  echo "❌ claims-assistant queue did not spike above 80 and drain below 10"
  promql 'max_over_time(vllm:num_requests_waiting[10m])' || true
  exit 1
fi
echo "✅ Setup complete: claims-assistant spike has drained"
