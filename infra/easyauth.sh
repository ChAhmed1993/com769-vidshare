#!/usr/bin/env bash
# Turn on built-in authentication ("Easy Auth") with GitHub sign-in.
#
# 1. On GitHub: Settings > Developer settings > OAuth Apps > New OAuth App, once per environment:
#      Homepage URL:               https://<function-app-host>
#      Authorization callback URL: https://<function-app-host>/.auth/login/github/callback
# 2. Run (in Cloud Shell, Bash):
#      APP=vidshare-5675-stg  GH_CLIENT_ID=... GH_CLIENT_SECRET=... bash infra/easyauth.sh
#      APP=vidshare-5675-prod GH_CLIENT_ID=... GH_CLIENT_SECRET=... bash infra/easyauth.sh
#
# Anonymous visitors can still watch videos ("AllowAnonymous"); the API itself
# decides which actions need a signed-in user.
set -euo pipefail
: "${APP:?Set APP to the Function App name}"
: "${GH_CLIENT_ID:?Set GH_CLIENT_ID}"
: "${GH_CLIENT_SECRET:?Set GH_CLIENT_SECRET}"
RG=rg-com769-vidshare

az account set --subscription "Azure for Students"
az webapp auth github update -g "$RG" -n "$APP" \
  --client-id "$GH_CLIENT_ID" --client-secret "$GH_CLIENT_SECRET" --yes -o none
az webapp auth update -g "$RG" -n "$APP" --enabled true --action AllowAnonymous \
  --enable-token-store false -o none
echo "Easy Auth (GitHub) enabled on $APP:"
az webapp auth show -g "$RG" -n "$APP" \
  --query "{enabled: properties.platform.enabled, action: properties.globalValidation.unauthenticatedClientAction, github: properties.identityProviders.gitHub.enabled}" -o table
