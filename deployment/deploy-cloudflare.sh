#!/usr/bin/env bash

set -euo pipefail
cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.."

mkdir -p var
exec 9>var/cloudflare-deploy.lock
flock -n 9 || exit 0

if [[ "$(git branch --show-current)" != main ]] || ! git diff --quiet HEAD --; then
    echo "The deployment checkout must be on main with no tracked local changes." >&2
    exit 1
fi

git fetch --no-tags origin main
revision=$(git rev-parse FETCH_HEAD)
if ! git merge-base --is-ancestor HEAD "$revision"; then
    echo "The deployment checkout has diverged from GitHub main." >&2
    exit 1
fi

stamp=var/cloudflare-deployed-revision
if [[ "$(git rev-parse HEAD)" == "$revision" && -f "$stamp" && "$(<"$stamp")" == "$revision" ]]; then
    exit 0
fi

git merge --ff-only "$revision"
docker compose -f docker-compose.cloudflare.yml up --build --wait --wait-timeout 180
printf '%s\n' "$revision" > "$stamp"
