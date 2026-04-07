#!/bin/sh
set -e

# Replace placeholders in config template with actual environment values
# Default to empty string if VITE_API_BASE_URL is not set
export VITE_API_BASE_URL="${VITE_API_BASE_URL:-}"
export VITE_GRAFANA_BASE_URL="${VITE_GRAFANA_BASE_URL:-}"
export VITE_COGNITO_REGION="${VITE_COGNITO_REGION:-}"
export VITE_COGNITO_USER_POOL_ID="${VITE_COGNITO_USER_POOL_ID:-}"
export VITE_COGNITO_USER_POOL_CLIENT_ID="${VITE_COGNITO_USER_POOL_CLIENT_ID:-}"
export VITE_COGNITO_DOMAIN="${VITE_COGNITO_DOMAIN:-}"

envsubst < /usr/share/nginx/html/config.js.template > /usr/share/nginx/html/config.js

# Start nginx
exec nginx -g "daemon off;"
