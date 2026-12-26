#!/usr/bin/env bash
# Puts a version in service on this server (docs/runbooks/deploy-ovh.md):
#   sudo /opt/atesta/deploy.sh <images.env>
#   sudo /opt/atesta/deploy.sh --back        the version before, without touching the database
# The file names every image by digest. On `app` the database is migrated and the framework catalog
# loaded first: if either fails, the running version is left alone. If the new version does not answer, the one before returns.
set -euo pipefail
CURRENT=/etc/atesta/images.env
MIGRATE=yes
FROM=${1:?the file with the new images, or --back}
# The version before does not know the newer schema, so it cannot run its migrations.
[ "$FROM" != --back ] || { FROM=$CURRENT.before MIGRATE=; }
NEW=$(mktemp) # a copy of its own: the file it reads may be one it replaces below
trap 'rm -f "$NEW"' EXIT
cp "$FROM" "$NEW"
cd /opt/atesta
if grep -vE '^(#.*)?$|^ATESTA_[A-Z]+_IMAGE=[a-z0-9./:_-]+@sha256:[0-9a-f]{64}$|^ATESTA_(WEB|SITE|ADMIN)_HOST=[a-z0-9.-]+$' "$NEW" >&2; then
  echo "each image must be pinned by digest" >&2
  exit 1
fi

services() { docker compose --env-file "$1" up -d --wait --wait-timeout 120 --remove-orphans; }

answers() { # every container up, and on `app` the API, the portal and the public site answer through the web
  ! docker compose --env-file "$1" ps -a --format '{{.State}}' | grep -qv running || return 1
  grep -q '^ATESTA_WEB_HOST=' "$1" || return 0
  local web site admin
  web=$(sed -n 's/^ATESTA_WEB_HOST=//p' "$1") site=$(sed -n 's/^ATESTA_SITE_HOST=//p' "$1")
  admin=$(sed -n 's/^ATESTA_ADMIN_HOST=//p' "$1")
  status() { curl -s --resolve "$1:443:127.0.0.1" -o /dev/null -w '%{http_code}' "https://$1$2"; }
  for _ in $(seq 30); do
    # The same answers as deploy.yml (signed out, and each host on its own service), and the site.
    if [ "$(status "$web" /api/v1/me)" = 401 ] && [ "$(status "$admin" /api/v1/staff)" = 401 ] &&
      [ "$(status "$web" /api/v1/staff)" = 404 ] && [ "$(status "$web" /app)" = 200 ] &&
      [ "$(status "$site" /)" = 200 ]; then
      return 0
    fi
    sleep 2
  done
  return 1
}

docker compose --env-file "$NEW" --profile once pull -q
if [ -n "$MIGRATE" ] && docker compose --env-file "$NEW" config --services | grep -q '^api$'; then
  docker compose --env-file "$NEW" run --rm migrate
  docker compose --env-file "$NEW" run --rm catalog
fi
if services "$NEW" && answers "$NEW"; then
  [ ! -f "$CURRENT" ] || cp -p "$CURRENT" "$CURRENT.before"
  install -m 600 "$NEW" "$CURRENT"
  # The launcher reads its images from its own file, so a scan never starts from an old one.
  scan=$(sed -n 's/^ATESTA_SCAN_IMAGE=//p' "$NEW")
  if [ -n "$scan" ]; then
    docker pull -q "$scan" >/dev/null
    grep -E '^ATESTA_(SCAN|EGRESS)_IMAGE=' "$NEW" | install -m 600 /dev/stdin /etc/atesta/launcher.env
    systemctl restart atesta-launcher
  fi
  echo "in service"
else
  echo "the new version does not answer" >&2
  if [ -f "$CURRENT" ]; then
    if services "$CURRENT"; then
      echo "the version before is back; the database keeps the new schema" >&2
    else
      echo "the version before does not start either: see docker compose ps" >&2
    fi
  fi
  exit 1
fi
