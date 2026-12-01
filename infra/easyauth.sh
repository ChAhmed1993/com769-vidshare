#!/usr/bin/env bash
# Turn on built-in authentication ("Easy Auth") with GitHub sign-in for one
# environment. Run in Azure Cloud Shell (Bash):
#
#   bash easyauth.sh staging
#   bash easyauth.sh production
#
# The script prints the two URLs to paste into a new GitHub OAuth App
# (GitHub > Settings > Developer settings > OAuth Apps > New OAuth App), then
# asks for that app's Client ID and client secret. The secret is typed hidden
# and is stored only in the Function App's authentication settings.
#
# Anonymous visitors can still watch videos ("AllowAnonymous"); the API itself
# decides which actions need a signed-in user.
set -euo pipefail

RG=rg-com769-vidshare
case "${1:-}" in
  staging)    APP=vidshare-5675-stg ;;
  production) APP=vidshare-5675-prod ;;
  *) echo "Usage: bash easyauth.sh staging|production"; exit 1 ;;
esac

az account set --subscription "Azure for Students"
# "az webapp auth" lives in the authV2 extension on some CLI versions.
az extension add --name authV2 --only-show-errors >/dev/null 2>&1 || true

HOST=$(az resource show -g "$RG" -n "$APP" --resource-type Microsoft.Web/sites \
  --query properties.defaultHostName -o tsv)
cat <<EOF

GitHub OAuth App for $1 - fill the form with:
  Application name:           VidShare ($1)
  Homepage URL:               https://$HOST
  Authorization callback URL: https://$HOST/.auth/login/github/callback

EOF
read -rp "Client ID: " GH_CLIENT_ID
read -rsp "Client secret (hidden while you paste): " GH_CLIENT_SECRET; echo
[ -n "$GH_CLIENT_ID" ] && [ -n "$GH_CLIENT_SECRET" ] || { echo "Both values are needed."; exit 1; }

az webapp auth github update -g "$RG" -n "$APP" \
  --client-id "$GH_CLIENT_ID" --client-secret "$GH_CLIENT_SECRET" --yes -o none
az webapp auth update -g "$RG" -n "$APP" --enabled true --action AllowAnonymous -o none
# Tell the app that identity headers now come from the platform (see vidshare/config.py).
az functionapp config appsettings set -g "$RG" -n "$APP" --settings EASY_AUTH_ENABLED=true -o none

echo "Easy Auth (GitHub) on $APP:"
az webapp auth show -g "$RG" -n "$APP" --query "{enabled: properties.platform.enabled, unauthenticated: properties.globalValidation.unauthenticatedClientAction, github: properties.identityProviders.gitHub.enabled}" -o table
echo "Try it: https://$HOST/.auth/login/github"
