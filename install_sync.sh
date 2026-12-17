#!/bin/sh
# Mac: sends Booth Timer sessions to the Booth every 5 minutes, in the background.
#   sh install_sync.sh            asks for your Booth token (WIDGET_SECRET)
#   sh install_sync.sh --remove   stops and removes the background sync
set -e

LABEL="com.booth.timer-sync"
DATA="$HOME/Library/Application Support/BoothTimer"
PLIST="$HOME/Library/LaunchAgents/$LABEL.plist"
LOG="$HOME/Library/Logs/BoothTimerSync.log"
URL="${BOOTH_URL:-https://the-booth-sooty.vercel.app/api/studio}"

launchctl bootout "gui/$(id -u)/$LABEL" 2>/dev/null || true
if [ "$1" = "--remove" ]; then
  rm -f "$PLIST"
  echo "Background sync removed. Sessions stay on this Mac in $DATA."
  exit 0
fi

if ! /usr/bin/python3 -c "import ssl, urllib.request" 2>/dev/null; then
  echo "This needs the Mac's python3. Run: xcode-select --install   then run this again."
  exit 1
fi

printf "Booth token (the WIDGET_SECRET your Shortcuts use; typing is hidden): "
stty -echo; read -r TOKEN; stty echo; echo
[ -n "$TOKEN" ] || { echo "No token entered."; exit 1; }

mkdir -p "$DATA" "$HOME/Library/LaunchAgents" "$HOME/Library/Logs"
cp "$(dirname "$0")/booth_sync.py" "$DATA/booth_sync.py"
# The token only lives in this file, readable by you alone.
umask 077
/usr/bin/python3 -c 'import json,sys; json.dump({"url": sys.argv[1], "token": sys.argv[2]}, open(sys.argv[3], "w"))' \
  "$URL" "$TOKEN" "$DATA/sync.json"

cat > "$PLIST" <<EOF
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>Label</key><string>$LABEL</string>
  <key>ProgramArguments</key>
  <array>
    <string>/usr/bin/python3</string>
    <string>$DATA/booth_sync.py</string>
  </array>
  <key>StartInterval</key><integer>300</integer>
  <key>RunAtLoad</key><true/>
  <key>StandardOutPath</key><string>$LOG</string>
  <key>StandardErrorPath</key><string>$LOG</string>
</dict>
</plist>
EOF

echo "Checking the connection..."
if /usr/bin/python3 "$DATA/booth_sync.py" --check && /usr/bin/python3 "$DATA/booth_sync.py"; then
  launchctl bootstrap "gui/$(id -u)" "$PLIST"
  echo "Done. Sessions now reach the Booth every 5 minutes. Log: $LOG"
else
  echo "That didn't work (see the message above), so the background sync wasn't turned on."
  echo "Fix it and run this again."
  exit 1
fi
