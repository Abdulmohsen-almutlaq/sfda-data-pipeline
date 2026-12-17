#!/bin/sh
set -eu

cd "$(dirname "$0")/.."
mkdir -p output
export APP_UID="${APP_UID:-$(id -u)}"
export APP_GID="${APP_GID:-$(id -g)}"

docker compose up -d --wait postgres
docker compose run --rm -T scraper "$@"
docker compose run --rm -T dbt build
