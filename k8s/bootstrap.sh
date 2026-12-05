#!/usr/bin/env bash
# Prépare le cluster Kubernetes local de Procura AI. Relançable sans risque (idempotent).
#
#   bash k8s/bootstrap.sh                 # depuis la racine du dépôt (Git Bash sous Windows)
#   IMAGE_TAG=develop bash k8s/bootstrap.sh   # déployer les images de develop au lieu de main
#
# Étapes : cluster minikube « procura » → cache des modèles IA → Secrets → application +
# monitoring → kubeconfig limité pour Jenkins (ao_ia_assistante_front/ci-infra/kube/config).
# Prérequis : la stack Docker du backend tourne (Postgres, MinIO, Qdrant, Ollama) ainsi que
# la stack CI (registre localhost:5001).
set -euo pipefail
cd "$(dirname "$0")/.."
export MSYS_NO_PATHCONV=1            # Git Bash : ne pas réécrire les chemins Linux (/data/...)

PROFILE=procura
K="kubectl --context $PROFILE"
REGISTRY_IN_CLUSTER=host.minikube.internal:5001
KUBE_DIR=ao_ia_assistante_front/ci-infra/kube

step() { printf '\n\033[1m==> %s\033[0m\n' "$*"; }

step "1/6 Cluster minikube « $PROFILE »"
if minikube status -p "$PROFILE" > /dev/null 2>&1; then
  echo "Déjà démarré."
else
  # Ports publiés sur le PC : 30080 appli, 30050 API, 30300 Grafana, 30090 Prometheus.
  minikube start -p "$PROFILE" --driver=docker --container-runtime=containerd \
    --kubernetes-version=v1.37.0 \
    --memory=6g --cpus=4 \
    --insecure-registry="$REGISTRY_IN_CLUSTER" \
    --ports=30080:30080,30050:30050,30300:30300,30090:30090
fi

step "2/6 Cache des modèles IA dans le nœud (/data/procura/hf-cache)"
if docker exec "$PROFILE" test -d /data/procura/hf-cache/hub; then
  echo "Déjà présent."
else
  echo "Copie depuis le volume Docker du backend (~7 Go, quelques minutes)..."
  docker run --rm -v ao_ia_assistante_back_hf_cache:/src:ro alpine \
      tar -C /src --exclude='*.incomplete' -cf - . \
    | docker exec -i "$PROFILE" sh -c 'mkdir -p /data/procura/hf-cache && tar -C /data/procura/hf-cache -xf -'
fi

step "3/6 Secrets (k8s/secrets.env)"
[ -f k8s/secrets.env ] || { echo "k8s/secrets.env manquant : copier k8s/secrets.env.example et le remplir." >&2; exit 1; }
set -a; . k8s/secrets.env; set +a
$K apply -f k8s/app/namespace.yaml -f k8s/monitoring/namespace.yaml
$K -n procura create secret generic procura-backend-secrets \
  --from-literal=POSTGRES_PASSWORD="$POSTGRES_PASSWORD" \
  --from-literal=MINIO_ROOT_PASSWORD="$MINIO_ROOT_PASSWORD" \
  --from-literal=JWT_SECRET_KEY="$JWT_SECRET_KEY" \
  --dry-run=client -o yaml | $K apply -f -
$K -n monitoring create secret generic grafana-admin \
  --from-literal=password="$GRAFANA_ADMIN_PASSWORD" \
  --dry-run=client -o yaml | $K apply -f -

step "4/6 Application (k8s/app) et monitoring (k8s/monitoring)"
$K apply -k k8s/app
$K apply -k k8s/monitoring
if [ -n "${IMAGE_TAG:-}" ]; then
  $K -n procura set image deployment/procura-backend backend="$REGISTRY_IN_CLUSTER/procura-backend:$IMAGE_TAG"
  $K -n procura set image deployment/procura-frontend frontend="$REGISTRY_IN_CLUSTER/procura-frontend:$IMAGE_TAG"
fi

step "5/6 kubeconfig de Jenkins (compte jenkins-deployer, droits limités au namespace procura)"
for _ in $(seq 1 30); do
  TOKEN=$($K -n procura get secret jenkins-deployer-token -o jsonpath='{.data.token}' 2>/dev/null || true)
  [ -n "$TOKEN" ] && break; sleep 2
done
CA=$($K config view --raw --minify -o jsonpath='{.clusters[0].cluster.certificate-authority-data}')
if [ -z "$CA" ]; then
  CA_FILE=$($K config view --raw --minify -o jsonpath='{.clusters[0].cluster.certificate-authority}')
  CA=$(base64 -w0 < "$CA_FILE")
fi
NODE_IP=$(minikube -p "$PROFILE" ip)
mkdir -p "$KUBE_DIR"
cat > "$KUBE_DIR/config" <<KUBECONFIG
apiVersion: v1
kind: Config
clusters:
  - name: procura
    cluster:
      server: https://$NODE_IP:8443
      certificate-authority-data: $CA
users:
  - name: jenkins-deployer
    user:
      token: $(echo "$TOKEN" | base64 -d)
contexts:
  - name: procura
    context: { cluster: procura, user: jenkins-deployer, namespace: procura }
current-context: procura
KUBECONFIG
echo "Écrit : $KUBE_DIR/config (API https://$NODE_IP:8443)"

step "6/6 Attente des déploiements"
$K -n monitoring rollout status deployment/prometheus --timeout=5m
$K -n monitoring rollout status deployment/grafana --timeout=5m
$K -n procura rollout status deployment/procura-frontend --timeout=5m
$K -n procura rollout status deployment/procura-backend --timeout=12m || \
  echo "Backend pas encore prêt (chargement des modèles ?) : kubectl --context $PROFILE -n procura get pods"

cat <<INFO

Application  : http://localhost:30080
API Swagger  : http://localhost:30050/api/docs
Grafana      : http://localhost:30300   (admin / GRAFANA_ADMIN_PASSWORD de k8s/secrets.env)
Prometheus   : http://localhost:30090

Pour que Jenkins puisse déployer (une fois) :
  cd ao_ia_assistante_front/ci-infra
  docker compose -f docker-compose.ci.yml -f docker-compose.k8s.yml up -d --build
INFO
