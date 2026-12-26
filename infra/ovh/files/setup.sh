#!/usr/bin/env bash
# Prepares one server (eu-hosting spec, docs/runbooks/deploy-ovh.md). Run as root on Debian 13, from
# this folder:
#   DATABASE_DEVICE=/dev/sdb ./setup.sh app     the web, the API, the portal and PostgreSQL
#   RESTORE=1 DATABASE_DEVICE=/dev/sdb ./setup.sh app     the same, to bring back a copy (restore.sh)
#   ./setup.sh jobs                             the worker, the scans, the antivirus and the erasures
# Safe to run again: it keeps data, keys and passwords that exist, and replaces settings.
# It creates the passwords itself and prints none.
set -euo pipefail
cd "$(dirname "$0")"
ROLE=${1:-}
case "$ROLE" in app | jobs) ;; *) echo "usage: setup.sh app | jobs" >&2; exit 2 ;; esac
[ "$(id -u)" = 0 ] || { echo "run as root" >&2; exit 1; }
. /etc/os-release
[ "$ID$VERSION_ID" = debian13 ] || { echo "this is written for Debian 13" >&2; exit 1; }
export DEBIAN_FRONTEND=noninteractive

put() { # mode owner source target
  install -D -m "$1" -o "${2%:*}" -g "${2#*:}" "$3" "$4"
}

repository() { # name, key address, key fingerprint, source line
  local key="/etc/apt/keyrings/$1.asc"
  curl -fsSL "$2" -o "$key.new"
  # apt trusts every key in the file, so it must hold this one and no other.
  [ "$(gpg --show-keys --with-colons "$key.new" | awk -F: '$1 == "pub" { p = 1 } $1 == "fpr" && p { print $10; p = 0 }')" = "$3" ] || {
    echo "the key of $1 is not the expected one, or it is not alone" >&2
    exit 1
  }
  mv "$key.new" "$key"
  chmod 644 "$key"
  echo "deb [signed-by=$key] $4" >"/etc/apt/sources.list.d/$1.list"
  chmod 644 "/etc/apt/sources.list.d/$1.list"
}

refresh() {
  # Debian's own daily job may hold the lists, and apt does not wait for that lock.
  for _ in {1..40}; do
    if apt-get update -q; then return; fi
    sleep 15
  done
  return 1
}

both() {
  # A new server is still installing its own things when it first answers.
  if command -v cloud-init >/dev/null; then cloud-init status --wait >/dev/null || true; fi
  put 644 root:root both/apt.conf /etc/apt/apt.conf.d/60atesta
  refresh
  apt-get install -y -q ca-certificates curl gnupg openssl python3 unattended-upgrades e2fsprogs python3-boto3
  install -d -m 755 /etc/apt/keyrings
  repository docker https://download.docker.com/linux/debian/gpg \
    9DC858229FC7DD38854AE2D88D81803C0EBFCD88 "https://download.docker.com/linux/debian trixie stable"
  refresh
  apt-get install -y -q docker-ce docker-ce-cli containerd.io docker-compose-plugin
  put 644 root:root both/docker.json /etc/docker/daemon.json
  put 644 root:root both/journald.conf /etc/systemd/journald.conf.d/atesta.conf
  put 644 root:root both/sshd.conf /etc/ssh/sshd_config.d/10-atesta.conf
  systemctl restart docker systemd-journald
  systemctl try-reload-or-restart ssh
  install -d -m 700 /etc/atesta
  install -d -m 755 /opt/atesta
  put 644 root:root "$ROLE/compose.yaml" /opt/atesta/compose.yaml
  put 755 root:root deploy.sh /opt/atesta/deploy.sh
  put 755 root:root both/watch.py /opt/atesta/watch.py
  put 644 root:root both/atesta-watch@.service /etc/systemd/system/atesta-watch@.service
  put 644 root:root both/atesta-watch@.timer /etc/systemd/system/atesta-watch@.timer
  systemctl daemon-reload
}

secret() { head -c 32 /dev/urandom | base64 | tr '+/' '-_' | tr -d '='; }

disk() { # the encrypted volume holds everything PostgreSQL writes
  mountpoint -q /var/lib/postgresql && return
  local device=${DATABASE_DEVICE:?the database volume, for example /dev/sdb}
  if ! blkid "$device" >/dev/null; then # never format a disk that has anything on it
    [ -z "$(lsblk -n -o NAME --raw "$device" | tail -n +2)" ] || { echo "$device has partitions" >&2; exit 1; }
    mkfs.ext4 -q "$device"
  fi
  install -d -m 755 /var/lib/postgresql
  echo "UUID=$(blkid -s UUID -o value "$device") /var/lib/postgresql ext4 noatime,nodev,nosuid 0 2" >>/etc/fstab
  systemctl daemon-reload
  mount /var/lib/postgresql
}

certificate() ( # an authority of its own for the database, whose key is deleted once used
  umask 077
  local dir=/etc/postgresql/atesta
  [ ! -f "$dir/server.crt" ] || exit 0
  install -d -m 750 -g postgres "$dir"
  local work
  work=$(mktemp -d)
  openssl req -x509 -newkey ec -pkeyopt ec_paramgen_curve:P-256 -nodes -days 3650 -subj "/CN=Atesta database authority" \
    -addext "basicConstraints=critical,CA:TRUE,pathlen:0" -addext "keyUsage=critical,keyCertSign" \
    -keyout "$work/ca.key" -out "$work/ca.crt" 2>/dev/null
  openssl req -newkey ec -pkeyopt ec_paramgen_curve:P-256 -nodes -subj "/CN=db.atesta.internal" \
    -keyout "$work/server.key" -out "$work/server.csr" 2>/dev/null
  printf 'subjectAltName=DNS:db.atesta.internal\nextendedKeyUsage=serverAuth\n' >"$work/ext"
  openssl x509 -req -in "$work/server.csr" -CA "$work/ca.crt" -CAkey "$work/ca.key" -days 3650 \
    -extfile "$work/ext" -out "$work/server.crt" 2>/dev/null
  put 640 root:postgres "$work/server.key" "$dir/server.key"
  put 644 root:root "$work/ca.crt" /etc/atesta/db-ca.pem
  put 644 root:root "$work/server.crt" "$dir/server.crt"
  rm -rf "$work"
)

database() (
  umask 077
  as_postgres() { runuser -u postgres -- "$@"; }
  as_postgres psql -Atqc "SELECT 1 FROM pg_database WHERE datname = 'atesta'" | grep -q 1 ||
    as_postgres createdb atesta
  as_postgres psql -q -v ON_ERROR_STOP=1 -d atesta <bootstrap.sql
  local role file name password
  while read -r role file name; do
    [ -f "$file" ] && grep -q "^$name=" "$file" && continue
    password=$(secret)
    # On standard input, so that it is in no process list.
    echo "ALTER ROLE $role LOGIN PASSWORD '$password'" | as_postgres psql -q -v ON_ERROR_STOP=1 -d atesta
    echo "$name=postgresql+psycopg://$role:$password@db.atesta.internal:5432/atesta" >>"$file"
  done <<'ROLES'
atesta_app /etc/atesta/database-app.env ATESTA_DATABASE_URL
atesta_owner /etc/atesta/database-owner.env ATESTA_MIGRATION_DATABASE_URL
atesta_operator /etc/atesta/database-operator.env ATESTA_OPERATOR_DATABASE_URL
ROLES
)

app() {
  repository pgdg https://www.postgresql.org/media/keys/ACCC4CF8.asc \
    B97B0AFCAA1A47F044F244A07FCC7D46ACCC4CF8 "https://apt.postgresql.org/pub/repos/apt trixie-pgdg main"
  refresh
  disk
  apt-get install -y -q postgresql-18 pgbackrest
  certificate
  # The private address can come up after PostgreSQL does.
  echo 'net.ipv4.ip_nonlocal_bind = 1' >/etc/sysctl.d/60-atesta.conf
  sysctl -q -p /etc/sysctl.d/60-atesta.conf
  put 644 root:root app/postgresql.conf /etc/postgresql/18/main/conf.d/atesta.conf
  put 640 postgres:postgres app/pg_hba.conf /etc/postgresql/18/main/pg_hba.conf
  put 644 root:root app/pgbackrest.conf /etc/pgbackrest.conf
  install -d -m 750 -g postgres /etc/pgbackrest /etc/pgbackrest/conf.d
  systemctl restart postgresql@18-main
  database
  for unit in app/*.service app/*.timer; do put 644 root:root "$unit" "/etc/systemd/system/$(basename "$unit")"; done
  systemctl daemon-reload
  if [ -n "${RESTORE:-}" ]; then
    # A new server for copies that exist: its own empty database must never reach them.
    echo "now write /etc/pgbackrest/conf.d/secret.conf and run app/restore.sh" >&2
  elif [ -f /etc/pgbackrest/conf.d/secret.conf ]; then
    runuser -u postgres -- pgbackrest --stanza=atesta stanza-create
    systemctl enable -q --now atesta-backup-full.timer atesta-backup-diff.timer
  else
    echo "NO COPIES YET: write /etc/pgbackrest/conf.d/secret.conf and run this again" >&2
  fi
}

jobs() {
  # The numbers are in jobs/compose.yaml.
  getent group atesta-scan >/dev/null || groupadd --gid 10010 atesta-scan
  getent group atesta-antivirus >/dev/null || groupadd --gid 10011 atesta-antivirus
  apt-get install -y -q clamav-daemon clamav-freshclam python3-cryptography
  usermod -a -G atesta-antivirus clamav
  put 644 root:root jobs/tmpfiles.conf /etc/tmpfiles.d/atesta.conf
  systemd-tmpfiles --create /etc/tmpfiles.d/atesta.conf
  put 644 root:root jobs/clamd.conf /etc/clamav/clamd.conf
  put 644 root:root jobs/apparmor-clamd /etc/apparmor.d/local/usr.sbin.clamd
  ! command -v apparmor_parser >/dev/null || apparmor_parser -r /etc/apparmor.d/usr.sbin.clamd || true
  install -d -m 700 /etc/atesta/scan-credentials
  put 644 root:root launcher.py /opt/atesta/launcher.py
  # The key that opens the connectors' keys never leaves this server. Its public half goes to `app`.
  install -d -m 700 /etc/atesta/connector-keys
  if [ ! -f /etc/atesta/connector-keys/public ]; then
    python3 -I /opt/atesta/launcher.py --new-key /etc/atesta/connector-keys >/etc/atesta/connector-keys/public.new
    mv /etc/atesta/connector-keys/public.new /etc/atesta/connector-keys/public
  fi
  for unit in jobs/*.service jobs/*.timer jobs/*.mount; do put 644 root:root "$unit" "/etc/systemd/system/$(basename "$unit")"; done
  systemctl daemon-reload
  # Debian's own unit would listen on another socket, open to every user (atesta-clamd.service).
  systemctl mask -q --now clamav-daemon.service clamav-daemon.socket
  systemctl enable -q --now clamav-freshclam
  systemctl enable -q --now 'run-atesta\x2dspool.mount' atesta-erasure.timer atesta-evidence-copy.timer
  systemctl enable -q atesta-clamd atesta-launcher
  # The first signatures can still be on their way: it keeps trying by itself.
  systemctl restart --no-block atesta-clamd
}

both
"$ROLE"
if [ -f /etc/atesta/watch.env ]; then
  systemctl enable -q --now "atesta-watch@$ROLE.timer"
else
  echo "NOBODY IS TOLD YET: write /etc/atesta/watch.env and run this again" >&2
fi
echo "$ROLE is ready for deploy.sh"
