#!/bin/sh
# Build the image, start a Kubernetes cluster inside Docker and run everything on it.
set -eu
cd "$(dirname "$0")/../.."
command -v kind >/dev/null || { echo "Install kind first: https://kind.sigs.k8s.io"; exit 1; }
LOCAL=deploy/k8s/overlays/local
if [ ! -f "$LOCAL/secrets.env" ]; then
  password=$(python3 -c "import secrets; print(secrets.token_urlsafe(24))")
  key=$(python3 -c "import base64, os; print(base64.urlsafe_b64encode(os.urandom(32)).decode())")
  (umask 077; printf 'POSTGRES_PASSWORD=%s\nDATABASE_URL=postgresql://toughcrowd:%s@postgres:5432/toughcrowd\nMASTER_KEY=%s\n' "$password" "$password" "$key" > "$LOCAL/secrets.env")
fi
kind get clusters | grep -qx toughcrowd || kind create cluster --name toughcrowd
docker build -t toughcrowd:local .
kind load docker-image toughcrowd:local --name toughcrowd
kubectl apply -k "$LOCAL"
kubectl -n toughcrowd wait --for=jsonpath='{.status.readyReplicas}'=1 statefulset --all --timeout=300s
kubectl -n toughcrowd wait --for=condition=complete job/migrate --timeout=300s
kubectl -n toughcrowd wait --for=condition=available deployment --all --timeout=300s
echo "Ready. Run this, then open http://localhost:8000"
echo "  kubectl -n toughcrowd port-forward service/api 8000:80"
