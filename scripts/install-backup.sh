#!/bin/zsh
# Installerer den ukentlige sikkerhetskopien: skriptet til ~/.treningslogg og jobben til launchd.
# Kjør på nytt etter endringer i backup.sh eller plist-filen.
set -euo pipefail
cd "$(dirname "$0")"
mkdir -p ~/.treningslogg ~/Treningslogg-backup
cp backup.sh ~/.treningslogg/backup.sh && chmod +x ~/.treningslogg/backup.sh
cp no.treningslogg.backup.plist ~/Library/LaunchAgents/
launchctl bootout "gui/$(id -u)/no.treningslogg.backup" 2>/dev/null || true
launchctl bootstrap "gui/$(id -u)" ~/Library/LaunchAgents/no.treningslogg.backup.plist
echo "Installert: hver søndag 20:00 til ~/Treningslogg-backup"
