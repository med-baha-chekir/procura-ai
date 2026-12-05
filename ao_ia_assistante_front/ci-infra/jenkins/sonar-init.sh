#!/bin/bash
# Initialisation automatique de SonarQube pour la CI (idempotent, relancé à chaque démarrage) :
#   1. attend que SonarQube soit prêt ;
#   2. remplace le mot de passe admin par défaut (admin/admin) au premier démarrage ;
#   3. génère un jeton d'analyse pour Jenkins s'il n'en existe pas de valide ;
#   4. déclare le webhook SonarQube -> Jenkins (nécessaire à l'étape Quality Gate) et autorise
#      le réseau de la CI comme destination (SonarQube bloque par défaut les adresses privées).
set -euo pipefail

SONAR="http://sonarqube:9000"
TOKEN_FILE="/run/sonar/sonar-token"
: "${SONAR_ADMIN_PASSWORD:?SONAR_ADMIN_PASSWORD manquant dans ci-infra/.env}"

echo "[sonar-init] Attente de SonarQube..."
until curl -sf "$SONAR/api/system/status" | grep -q '"status":"UP"'; do
  sleep 5
done
echo "[sonar-init] SonarQube est prêt."

if curl -sf -u admin:admin "$SONAR/api/authentication/validate" | grep -q '"valid":true'; then
  echo "[sonar-init] Remplacement du mot de passe admin par défaut."
  curl -sf -u admin:admin -X POST "$SONAR/api/users/change_password" \
    --data-urlencode "login=admin" \
    --data-urlencode "previousPassword=admin" \
    --data-urlencode "password=${SONAR_ADMIN_PASSWORD}"
fi
AUTH="admin:${SONAR_ADMIN_PASSWORD}"

if ! curl -sf -u "$AUTH" "$SONAR/api/authentication/validate" | grep -q '"valid":true'; then
  echo "[sonar-init] ERREUR : SONAR_ADMIN_PASSWORD ne correspond pas au mot de passe admin de SonarQube." >&2
  exit 1
fi

# Jeton : on garde l'existant s'il est encore valide (Jenkins l'utilise peut-être déjà).
if [ -s "$TOKEN_FILE" ] && curl -sf -u "$(cat "$TOKEN_FILE"):" "$SONAR/api/authentication/validate" | grep -q '"valid":true'; then
  echo "[sonar-init] Jeton Jenkins existant toujours valide."
else
  echo "[sonar-init] Génération d'un nouveau jeton pour Jenkins."
  curl -s -u "$AUTH" -X POST "$SONAR/api/user_tokens/revoke" --data-urlencode "name=jenkins" > /dev/null || true
  TOKEN=$(curl -sf -u "$AUTH" -X POST "$SONAR/api/user_tokens/generate" --data-urlencode "name=jenkins" \
    | sed -E 's/.*"token":"([^"]+)".*/\1/')
  mkdir -p "$(dirname "$TOKEN_FILE")"
  printf '%s' "$TOKEN" > "$TOKEN_FILE"
fi

if curl -sf -u "$AUTH" "$SONAR/api/webhooks/list" | grep -q 'sonarqube-webhook'; then
  echo "[sonar-init] Webhook Jenkins déjà déclaré."
else
  echo "[sonar-init] Déclaration du webhook vers Jenkins."
  curl -sf -u "$AUTH" -X POST "$SONAR/api/webhooks/create" \
    --data-urlencode "name=Jenkins" \
    --data-urlencode "url=http://jenkins:8080/sonarqube-webhook/" > /dev/null
fi

echo "[sonar-init] Autorisation du réseau ${CI_SUBNET:-172.30.250.0/24} pour les webhooks."
curl -sf -u "$AUTH" -X POST "$SONAR/api/settings/set" \
  --data-urlencode "key=sonar.validateWebhooks.allowedAddresses" \
  --data-urlencode "values=${CI_SUBNET:-172.30.250.0/24}" > /dev/null

echo "[sonar-init] Terminé."
