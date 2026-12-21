#!/bin/zsh
# Sikkerhetskopi av databasen på serveren til denne Macen (~/Treningslogg-backup).
# Kjøres hver søndag kveld av launchd fra ~/.treningslogg/backup.sh (installeres med scripts/install-backup.sh),
# eller for hånd: scripts/backup.sh
# Tar en konsistent kopi på serveren (sqlite backup), sjekker at den er hel, og beholder de 12 nyeste.
set -euo pipefail

APP=treningslogg-1b1f
FLY=/opt/homebrew/bin/fly
DIR="$HOME/Treningslogg-backup"
KEEP=12
# Python på serveren: kopierer databasen og skriver den ut som base64 (scripts/backup.sh lager ingen filer der)
DUMP=aW1wb3J0IGJhc2U2NCwgb3MsIHNxbGl0ZTMsIHN5cwpzID0gc3FsaXRlMy5jb25uZWN0KCIvZGF0YS90cmVuaW5nLmRiIik7IGQgPSBzcWxpdGUzLmNvbm5lY3QoIi90bXAvYmFja3VwLmRiIik7IHMuYmFja3VwKGQpOyBkLmNsb3NlKCkKc3lzLnN0ZG91dC53cml0ZShiYXNlNjQuYjY0ZW5jb2RlKG9wZW4oIi90bXAvYmFja3VwLmRiIiwgInJiIikucmVhZCgpKS5kZWNvZGUoKSk7IG9zLnJlbW92ZSgiL3RtcC9iYWNrdXAuZGIiKQo=

mkdir -p "$DIR"
out="$DIR/trening-$(date +%F).db"
tmp="$(mktemp)"
# Feiler noe (f.eks. utløpt innlogging hos Fly), står det i loggen og du får et varsel på Macen
finish() {
  code=$?
  rm -f "$tmp" "$tmp.b64"
  if (( code != 0 )); then
    echo "$(date '+%F %T') FEIL: ingen sikkerhetskopi (kode $code). Prøv: fly auth login" >&2
    osascript -e 'display notification "Kjør «fly auth login» i terminalen, og så scripts/backup.sh." with title "Treningslogg: sikkerhetskopien feilet"' || true
  fi
}
trap finish EXIT

curl -s -o /dev/null --max-time 30 "https://$APP.fly.dev/" || true  # vekk maskinen hvis den sover
"$FLY" ssh console -a "$APP" -C "sh -c 'echo $DUMP | base64 -d | python3'" 2>/dev/null | grep -v '^Connecting' > "$tmp.b64"
base64 -d < "$tmp.b64" > "$tmp"

if [[ "$(sqlite3 "$tmp" 'PRAGMA integrity_check')" != "ok" ]]; then
  echo "$(date '+%F %T') FEIL: kopien er ikke hel" >&2
  exit 1
fi
mv "$tmp" "$out"
echo "$(date '+%F %T') ok: $out ($(sqlite3 "$out" 'SELECT COUNT(*) FROM sessions') økter)"

# Behold de nyeste
ls -1t "$DIR"/trening-*.db | tail -n +$((KEEP + 1)) | while read -r f; do rm -f "$f"; done
