#!/usr/bin/env bash
# Brings the database back from its copies onto this server (docs/runbooks/deploy-ovh.md, "Restore"):
#   ./restore.sh latest | ./restore.sh "2026-12-25 16:55:00+00"
# Run it on a server where setup.sh app has finished. It REPLACES this server's database, so it asks for
# the server's name unless the database is empty. Nothing may be writing: stop `jobs` first, and never
# run it while the old server is alive, because both would write to the same copies.
set -euo pipefail
WHEN=${1:?latest, or a moment with its time zone}
PG="runuser -u postgres --"
[ "$(id -u)" = 0 ] || { echo "run as root" >&2; exit 1; }
[ -f /etc/pgbackrest/conf.d/secret.conf ] || { echo "write /etc/pgbackrest/conf.d/secret.conf first" >&2; exit 1; }
target=(--type=default)
if [ "$WHEN" != latest ]; then
  date -d "$WHEN" >/dev/null
  [[ "$WHEN" =~ (Z|[+-][0-9]{2}(:?[0-9]{2})?)$ ]] || { echo "say the time zone, for example +00" >&2; exit 1; }
  target=(--type=time "--target=$WHEN" --target-action=promote)
fi
# Only a database that answers and has no tables is replaced without asking.
tables=$($PG psql -d atesta -Atqc "SELECT count(*) FROM pg_tables WHERE tablename = 'organizations'" 2>/dev/null) || tables=unknown
if [ "$tables" != 0 ]; then
  read -rp "This server has a database. Type its name ($(hostname)) to replace it: " answer
  [ "$answer" = "$(hostname)" ] || exit 1
fi

start=$(date +%s)
docker ps -q --filter name=atesta- | xargs -r docker stop >/dev/null
systemctl stop atesta-backup-full.timer atesta-backup-diff.timer 2>/dev/null || true
systemctl stop postgresql@18-main
$PG pgbackrest --stanza=atesta --delta "${target[@]}" restore
systemctl start postgresql@18-main
until [ "$($PG psql -Atqc 'SELECT pg_is_in_recovery()' 2>/dev/null)" = f ]; do
  systemctl is-active -q postgresql@18-main || { echo "it stopped: journalctl -u postgresql@18-main" >&2; exit 1; }
  sleep 1
done
# The copy brings the passwords it was made with; this server's files have its own.
for file in app owner operator; do
  url=$(sed -n 's/^ATESTA_[A-Z_]*DATABASE_URL=//p' "/etc/atesta/database-$file.env")
  login=${url#*://} login=${login%@*}
  echo "ALTER ROLE ${login%%:*} LOGIN PASSWORD '${login#*:}'" | $PG psql -q -v ON_ERROR_STOP=1 -d atesta
done
systemctl enable -q --now atesta-backup-full.timer atesta-backup-diff.timer
$PG pgbackrest --stanza=atesta check
echo "restored in $(($(date +%s) - start)) seconds; now run deploy.sh and the restore check"
