#!/usr/bin/env bash
# Run from this folder against a disposable KIND cluster. Never point it at a shared cluster.
cd "$(dirname "$0")"
CTX=$(kubectl config current-context 2>/dev/null || true)
case "$CTX" in
  kind-*|k3d-*) ;;
  *) echo "Refusing to run: kubectl context '$CTX' is not a local KIND or k3d cluster." >&2; exit 1 ;;
esac
kubectl delete namespace app-312 --ignore-not-found
