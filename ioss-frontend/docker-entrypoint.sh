#!/bin/sh
set -e

# Replace placeholders in config template with actual environment values
# Default to empty string if VITE_API_BASE_URL is not set
export VITE_API_BASE_URL="${VITE_API_BASE_URL:-}"

envsubst < /usr/share/nginx/html/config.js.template > /usr/share/nginx/html/config.js

# Start nginx
exec nginx -g "daemon off;"

