#!/usr/bin/env bash
set -euo pipefail

vals=$(azd env get-values)
acrName=$(echo "$vals" | sed -n 's/^acrName="\(.*\)"/\1/p')
rg=$(echo "$vals" | sed -n 's/^AZURE_RESOURCE_GROUP="\(.*\)"/\1/p')

if [ -z "$acrName" ]; then
    echo "Error: acrName not found in azd env. Did 'azd provision' succeed?" >&2
    exit 1
fi

acrArgs=("acr" "build" "--registry" "$acrName" "--image" "swarm-worker:latest" "--no-logs")
if [ -n "$rg" ]; then
    acrArgs+=("--resource-group" "$rg")
fi

echo "Building swarm-worker image into $acrName (rg=$rg)..."
az "${acrArgs[@]}" "$(dirname "$0")"
echo "swarm-worker image built successfully."
