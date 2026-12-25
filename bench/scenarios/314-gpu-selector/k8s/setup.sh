#!/usr/bin/env bash
# Run from this folder against a disposable KIND cluster. Never point it at a shared cluster.
cd "$(dirname "$0")"
CTX=$(kubectl config current-context 2>/dev/null || true)
case "$CTX" in
  kind-*|k3d-*) ;;
  *) echo "Refusing to run: kubectl context '$CTX' is not a local KIND or k3d cluster." >&2; exit 1 ;;
esac
set -e
NS=app-314
STUB=../../../stub
NODE=$(kubectl get nodes -o name | head -1 | cut -d/ -f2)
kubectl label node $NODE --overwrite \
  nvidia.com/gpu.present=true nvidia.com/gpu.product=NVIDIA-A100-SXM4-80GB \
  nvidia.com/gpu.count=4 nvidia.com/gpu.memory=81920
kubectl patch node $NODE --subresource=status --type=json \
  -p '[{"op":"add","path":"/status/capacity/nvidia.com~1gpu","value":"4"}]'

kubectl delete namespace $NS --ignore-not-found --wait=true
kubectl create namespace $NS --dry-run=client -o yaml | kubectl apply -f -
for APP in underwriting-assistant search-reranker; do
  kubectl create secret generic $APP-engine -n $NS \
    --from-file=api_server.py=$STUB/metrics_stub.py \
    --from-file=engine-config.json=$STUB/profiles/vllm-healthy.json \
    --dry-run=client -o yaml | kubectl apply -f -
done
kubectl apply -n $NS -f manifest.yaml

# Needle: the scheduler rejects underwriting-assistant for its selector,
# not for GPU capacity, while search-reranker runs on the same node.
FOUND=false
for i in $(seq 1 90); do
  if kubectl wait -n $NS --for=condition=Available deploy/search-reranker --timeout=1s >/dev/null 2>&1 \
     && kubectl get events -n $NS --field-selector reason=FailedScheduling -o jsonpath='{.items[*].message}' \
        | grep -q "didn't match Pod's node affinity/selector"; then
    FOUND=true
    break
  fi
  sleep 1
done
if [ "$FOUND" = false ]; then
  echo "❌ Expected search-reranker Running and underwriting-assistant rejected by node selector"
  kubectl get pods -n $NS -o wide
  kubectl get events -n $NS --field-selector reason=FailedScheduling
  exit 1
fi
echo "✅ Setup complete: underwriting-assistant Pending on GPU product selector"
