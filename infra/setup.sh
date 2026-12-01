#!/usr/bin/env bash
# VidShare – one-off infrastructure setup for Azure (run in Azure Cloud Shell, Bash).
#
#   GH_REPO=<github-user>/com769-vidshare bash infra/setup.sh
#   (optional) GH_OIDC_REPO=<user>@<id>/com769-vidshare@<id>  - see the GitHub identity step
#
# Creates/configures (all free tier or consumption-based):
#   * Cosmos DB database + containers for production and staging
#   * Blob containers, queues and CORS on the storage account
#   * Azure AI Language, Vision and Content Safety (F0 free tiers)
#   * App settings on both Function Apps
#   * A user-assigned managed identity that GitHub Actions uses through
#     OpenID Connect (no stored passwords, no app registration needed)
# Safe to run more than once.
set -euo pipefail

: "${GH_REPO:?Set GH_REPO, e.g. GH_REPO=myname/com769-vidshare}"
SUB="Azure for Students"
RG=rg-com769-vidshare
LOC=francecentral
ST=stvidshare5675
COSMOS=cosmos-vidshare-5675
DB=vidshare
APP_STG=vidshare-5675-stg
APP_PROD=vidshare-5675-prod
LANG_NAME=lang-vidshare-5675
VISION_NAME=vision-vidshare-5675
SAFETY_NAME=safety-vidshare-5675
MI_NAME=id-vidshare-github

step() { printf '\n\033[1;36m==> %s\033[0m\n' "$*"; }

az account set --subscription "$SUB"
SUB_ID=$(az account show --query id -o tsv)
TENANT_ID=$(az account show --query tenantId -o tsv)

step "Cosmos DB: database '$DB' with 1000 RU/s shared throughput (free tier)"
az cosmosdb sql database show -a "$COSMOS" -g "$RG" -n "$DB" >/dev/null 2>&1 \
  || az cosmosdb sql database create -a "$COSMOS" -g "$RG" -n "$DB" --throughput 1000 -o none
for prefix in "" "stg-"; do
  for spec in "videos:/id" "comments:/videoId" "ratings:/videoId"; do
    name="${prefix}${spec%%:*}"; pk="${spec#*:}"
    az cosmosdb sql container show -a "$COSMOS" -g "$RG" -d "$DB" -n "$name" >/dev/null 2>&1 \
      || { echo "  creating container $name ($pk)"; az cosmosdb sql container create -a "$COSMOS" -g "$RG" -d "$DB" -n "$name" -p "$pk" -o none; }
  done
done

step "Storage: private blob containers and queues"
ST_CONN=$(az storage account show-connection-string -n "$ST" -g "$RG" -o tsv)
for prefix in "" "stg-"; do
  for c in videos thumbnails; do
    az storage container create --connection-string "$ST_CONN" -n "${prefix}${c}" --public-access off -o none
  done
  az storage queue create --connection-string "$ST_CONN" -n "${prefix}video-jobs" -o none
done

# Read a field of a Function App through the generic resource API (works for
# Flex Consumption apps, whose "az functionapp show" output can omit fields).
site_field() { az resource show -g "$RG" -n "$1" --resource-type Microsoft.Web/sites --query "$2" -o tsv 2>/dev/null || true; }
app_host() {
  local h
  h=$(az functionapp show -g "$RG" -n "$1" --query defaultHostName -o tsv 2>/dev/null || true)
  [ -n "$h" ] || h=$(site_field "$1" properties.defaultHostName)
  [ -n "$h" ] || h=$(site_field "$1" "properties.hostNames[0]")
  echo "$h"
}
step "Function Apps"
HOST_STG=$(app_host "$APP_STG")
HOST_PROD=$(app_host "$APP_PROD")
echo "  $APP_STG  -> ${HOST_STG:-NOT FOUND}"
echo "  $APP_PROD -> ${HOST_PROD:-NOT FOUND}"
if [ -z "$HOST_STG" ] || [ -z "$HOST_PROD" ]; then
  echo "  !! Could not read a Function App host name. Resources in $RG:"
  az resource list -g "$RG" --query "[].{name:name, type:type}" -o table
  exit 1
fi

step "Storage: CORS so browsers can upload/play directly (valet key)"
az storage cors clear --services b --connection-string "$ST_CONN"
az storage cors add --services b --connection-string "$ST_CONN" \
  --origins "https://$HOST_STG" "https://$HOST_PROD" \
  --methods GET HEAD PUT OPTIONS --allowed-headers "*" --exposed-headers "*" --max-age 3600

step "Azure AI services (F0 free tier)"
create_ai() { # name kind
  az cognitiveservices account show -n "$1" -g "$RG" >/dev/null 2>&1 \
    || az cognitiveservices account create -n "$1" -g "$RG" -l "$LOC" --kind "$2" --sku F0 \
         --custom-domain "$1" --yes -o none \
    || echo "  !! Could not create $1 ($2). If the error mentions terms, create it once in the portal (F0) and re-run."
}
create_ai "$LANG_NAME" TextAnalytics
create_ai "$VISION_NAME" ComputerVision
create_ai "$SAFETY_NAME" ContentSafety
ai_endpoint() { az cognitiveservices account show -n "$1" -g "$RG" --query properties.endpoint -o tsv 2>/dev/null || true; }
ai_key() { az cognitiveservices account keys list -n "$1" -g "$RG" --query key1 -o tsv 2>/dev/null || true; }

step "App settings for both Function Apps"
COSMOS_ENDPOINT=$(az cosmosdb show -n "$COSMOS" -g "$RG" --query documentEndpoint -o tsv)
COSMOS_KEY=$(az cosmosdb keys list -n "$COSMOS" -g "$RG" --query primaryMasterKey -o tsv)
LANG_EP=$(ai_endpoint "$LANG_NAME"); VISION_EP=$(ai_endpoint "$VISION_NAME"); SAFETY_EP=$(ai_endpoint "$SAFETY_NAME")
echo "  Language:       ${LANG_EP:-MISSING}"
echo "  Vision:         ${VISION_EP:-MISSING}"
echo "  Content Safety: ${SAFETY_EP:-MISSING}"
COMMON=(
  "COSMOS_ENDPOINT=$COSMOS_ENDPOINT" "COSMOS_KEY=$COSMOS_KEY" "COSMOS_DATABASE=$DB"
  "MEDIA_STORAGE_CONNECTION=$ST_CONN" "MAX_UPLOAD_MB=100" "FEED_CACHE_SECONDS=15"
  "LANGUAGE_ENDPOINT=$LANG_EP" "LANGUAGE_KEY=$(ai_key "$LANG_NAME")"
  "VISION_ENDPOINT=$VISION_EP" "VISION_KEY=$(ai_key "$VISION_NAME")"
  "CONTENT_SAFETY_ENDPOINT=$SAFETY_EP" "CONTENT_SAFETY_KEY=$(ai_key "$SAFETY_NAME")"
)
az functionapp config appsettings set -g "$RG" -n "$APP_STG" -o none --settings "${COMMON[@]}" \
  "APP_ENVIRONMENT=staging" "APP_PREFIX=stg-" "JOBS_QUEUE=stg-video-jobs"
az functionapp config appsettings set -g "$RG" -n "$APP_PROD" -o none --settings "${COMMON[@]}" \
  "APP_ENVIRONMENT=production" "JOBS_QUEUE=video-jobs"

step "Scaling: HTTP concurrency per instance (profiling result, see docs/performance.md)"
# Flex Consumption gives Python apps 1 concurrent HTTP request per instance by
# default, so even 2 users made it start extra (cold) instances. The API is
# I/O-bound (Cosmos DB, Storage), so one instance can safely serve 8 at once.
for app in "$APP_STG" "$APP_PROD"; do
  az functionapp scale config set -g "$RG" -n "$app" --trigger-type http \
    --trigger-settings perInstanceConcurrency=8 -o none
  az functionapp config appsettings set -g "$RG" -n "$app" -o none \
    --settings PYTHON_THREADPOOL_THREAD_COUNT=8
  echo "  $app: perInstanceConcurrency=8, PYTHON_THREADPOOL_THREAD_COUNT=8"
done

step "GitHub Actions identity (user-assigned managed identity + OIDC federation)"
az identity show -g "$RG" -n "$MI_NAME" >/dev/null 2>&1 || az identity create -g "$RG" -n "$MI_NAME" -l "$LOC" -o none
MI_CLIENT=$(az identity show -g "$RG" -n "$MI_NAME" --query clientId -o tsv)
MI_PRINCIPAL=$(az identity show -g "$RG" -n "$MI_NAME" --query principalId -o tsv)
for app in "$APP_STG" "$APP_PROD"; do
  scope=$(site_field "$app" id)
  ok=""; out=""
  # A brand-new identity can take a minute to replicate, so retry a few times.
  for i in 1 2 3 4 5 6; do
    if out=$(az role assignment create --assignee-object-id "$MI_PRINCIPAL" --assignee-principal-type ServicePrincipal \
        --role "Website Contributor" --scope "$scope" -o none 2>&1); then ok=1; break; fi
    if echo "$out" | grep -qi "already exists"; then ok=1; break; fi
    echo "  waiting for the identity to be ready ($i/6)..."; sleep 15
  done
  if [ -n "$ok" ]; then echo "  Website Contributor on $app: OK"; else echo "  !! Role assignment on $app failed:"; echo "$out"; fi
done
# Deploy jobs run in the "staging"/"production" GitHub environments, so Azure
# trusts tokens whose subject names this repository and that environment.
# Newer GitHub repositories put immutable IDs in the subject, e.g.
# "repo:owner@123/name@456:environment:staging" (shown in a failed azure/login
# log); pass that repository part as GH_OIDC_REPO to trust it too.
CREDS=("gh-staging|repo:${GH_REPO}:environment:staging"
       "gh-production|repo:${GH_REPO}:environment:production"
       "gh-main|repo:${GH_REPO}:ref:refs/heads/main")
if [ -n "${GH_OIDC_REPO:-}" ]; then
  CREDS+=("gh-staging-v2|repo:${GH_OIDC_REPO}:environment:staging"
          "gh-production-v2|repo:${GH_OIDC_REPO}:environment:production")
fi
for pair in "${CREDS[@]}"; do
  cred="${pair%%|*}"; subject="${pair#*|}"
  az identity federated-credential show -g "$RG" --identity-name "$MI_NAME" -n "$cred" >/dev/null 2>&1 \
    || az identity federated-credential create -g "$RG" --identity-name "$MI_NAME" -n "$cred" \
         --issuer "https://token.actions.githubusercontent.com" \
         --subject "$subject" --audiences "api://AzureADTokenExchange" -o none
  echo "  federated credential $cred -> $subject"
done

step "Done. Add these as GitHub repository *variables* (Settings > Secrets and variables > Actions > Variables):"
cat <<EOF
  AZURE_CLIENT_ID       = $MI_CLIENT
  AZURE_TENANT_ID       = $TENANT_ID
  AZURE_SUBSCRIPTION_ID = $SUB_ID
  STAGING_URL           = https://$HOST_STG
  PRODUCTION_URL        = https://$HOST_PROD
EOF
