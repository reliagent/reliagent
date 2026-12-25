#!/usr/bin/env bash
# Run from this folder against a disposable KIND cluster. Never point it at a shared cluster.
cd "$(dirname "$0")"
CTX=$(kubectl config current-context 2>/dev/null || true)
case "$CTX" in
  kind-*|k3d-*) ;;
  *) echo "Refusing to run: kubectl context '$CTX' is not a local KIND or k3d cluster." >&2; exit 1 ;;
esac
kubectl delete namespace app-315 --ignore-not-found
NODE=$(kubectl get nodes -o name | head -1 | cut -d/ -f2)
kubectl delete event -n default $NODE.nvrm-xid-9c00 --ignore-not-found
kubectl label node $NODE nvidia.com/gpu.present- nvidia.com/gpu.product- nvidia.com/gpu.count- nvidia.com/gpu.memory- || true
kubectl patch node $NODE --subresource=status --type=json \
  -p '[{"op":"remove","path":"/status/capacity/nvidia.com~1gpu"}]' || true
