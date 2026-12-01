#!/usr/bin/env bash
# Turn on built-in authentication ("Easy Auth") with GitHub sign-in for one
# environment. Run in Azure Cloud Shell (Bash):
#
#   bash easyauth.sh staging
#   bash easyauth.sh production
#
# The script prints the URLs to paste into a new GitHub OAuth App
# (GitHub > Settings > Developer settings > OAuth Apps > New OAuth App), then
# asks for that app's Client ID and client secret. The secret is typed hidden
# and is stored only as an app setting that the platform's auth module reads.
#
# Anonymous visitors can still watch videos ("AllowAnonymous"); the API itself
# decides which actions need a signed-in user.
#
# The settings are written straight to the site's authsettingsV2 resource with
# "az rest", because "az webapp auth" refuses to configure a Flex Consumption
# app that has never had authentication set up ("app is using auth v1").
set -euo pipefail

RG=rg-com769-vidshare
API=2023-12-01
case "${1:-}" in
  staging)    APP=vidshare-5675-stg ;;
  production) APP=vidshare-5675-prod ;;
  *) echo "Usage: bash easyauth.sh staging|production"; exit 1 ;;
esac

az account set --subscription "Azure for Students"
SITE_ID=$(az resource show -g "$RG" -n "$APP" --resource-type Microsoft.Web/sites --query id -o tsv)
HOST=$(az resource show -g "$RG" -n "$APP" --resource-type Microsoft.Web/sites \
  --query properties.defaultHostName -o tsv)
cat <<EOF

GitHub OAuth App for $1 - fill the form with:
  Application name:           VidShare ($1)
  Homepage URL:               https://$HOST
  Authorization callback URL: https://$HOST/.auth/login/github/callback
  (newer GitHub form: put the callback URL in the "Redirect URI" box)

EOF
read -rp "Client ID: " GH_CLIENT_ID
read -rsp "Client secret (hidden while you paste): " GH_CLIENT_SECRET; echo
[ -n "$GH_CLIENT_ID" ] && [ -n "$GH_CLIENT_SECRET" ] || { echo "Both values are needed."; exit 1; }

# 1) The secret lives in an app setting; the auth config only names that setting.
az functionapp config appsettings set -g "$RG" -n "$APP" -o none --only-show-errors \
  --settings "GITHUB_PROVIDER_AUTHENTICATION_SECRET=$GH_CLIENT_SECRET"

# 2) Authentication settings (v2): GitHub provider, anonymous access allowed.
BODY=$(mktemp)
cat > "$BODY" <<EOF
{
  "properties": {
    "platform": { "enabled": true, "runtimeVersion": "~1" },
    "globalValidation": {
      "requireAuthentication": false,
      "unauthenticatedClientAction": "AllowAnonymous"
    },
    "identityProviders": {
      "gitHub": {
        "enabled": true,
        "registration": {
          "clientId": "$GH_CLIENT_ID",
          "clientSecretSettingName": "GITHUB_PROVIDER_AUTHENTICATION_SECRET"
        },
        "login": { "scopes": [] }
      }
    },
    "login": { "tokenStore": { "enabled": false } },
    "httpSettings": { "requireHttps": true }
  }
}
EOF
az rest --method put --url "https://management.azure.com${SITE_ID}/config/authsettingsV2?api-version=${API}" \
  --body @"$BODY" -o none
rm -f "$BODY"

# 3) Tell the app that identity headers now come from the platform (see vidshare/config.py).
az functionapp config appsettings set -g "$RG" -n "$APP" -o none --only-show-errors \
  --settings EASY_AUTH_ENABLED=true

echo "Easy Auth (GitHub) on $APP:"
az rest --method get --url "https://management.azure.com${SITE_ID}/config/authsettingsV2?api-version=${API}" \
  --query "{enabled: properties.platform.enabled, unauthenticated: properties.globalValidation.unauthenticatedClientAction, github: properties.identityProviders.gitHub.enabled}" -o table
echo "Try it: https://$HOST/.auth/login/github"
