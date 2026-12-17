#!/bin/sh
# Mac: copies BoothTimer into Live's User Library so it shows up as a Control Surface.
#   sh install.sh
#   sh install.sh "/Volumes/Studio/Ableton/User Library"
set -e

LIB="${1:-$HOME/Music/Ableton/User Library}"
if [ ! -d "$LIB" ]; then
  echo "No User Library at '$LIB'."
  echo "Find yours in Live: Settings > Library > Location of User Library, then run: sh install.sh \"<that path>\""
  exit 1
fi

TARGET="$LIB/Remote Scripts/BoothTimer"
mkdir -p "$TARGET"
cp "$(dirname "$0")"/BoothTimer/*.py "$TARGET/"
rm -rf "$TARGET/__pycache__"  # Live recompiles from the new files
mkdir -p "$LIB/Booth Timer"
cp "$(dirname "$0")/device/Booth Timer Display.amxd" "$LIB/Booth Timer/"
echo "Installed to $TARGET"
echo "Display device: browser > User Library > Booth Timer"
echo "Restart Live, then Settings > Link, Tempo & MIDI > Control Surface: BoothTimer (Input/Output: None)."
