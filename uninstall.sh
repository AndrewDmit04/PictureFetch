#!/bin/bash
# PictureFetch uninstaller (macOS)
# Removes the plugin from DaVinci Resolve. Optionally removes PictureFetch's settings.
# Never touches your Pictures folder, your downloaded pictures or your Resolve projects.
set -euo pipefail

SCRIPTS_DIR="$HOME/Library/Application Support/Blackmagic Design/DaVinci Resolve/Fusion/Scripts/Utility"
SETTINGS_DIR="$HOME/Library/Application Support/PictureFetch"
CACHE_DIR="$HOME/Library/Caches/PictureFetch"

ok()  { printf "  \033[32m✓\033[0m %s\n" "$*"; }
ask() { local r; read -r -p "  $1 [y/N] " r; [[ "$r" =~ ^[Yy]$ ]]; }

printf "\033[1mPictureFetch uninstaller\033[0m\n"

if [[ -f "$SCRIPTS_DIR/PictureFetch.py" ]]; then
    rm -f "$SCRIPTS_DIR/PictureFetch.py"
    ok "Removed PictureFetch from Resolve's Scripts menu"
else
    ok "The plugin wasn't installed"
fi

# Temp files are always safe to remove.
rm -rf "$CACHE_DIR"
ok "Removed temporary files"

if [[ -d "$SETTINGS_DIR" ]]; then
    if ask "Also delete PictureFetch's settings (your Pictures folder choice, last options)?"; then
        rm -rf "$SETTINGS_DIR"
        ok "Removed settings"
    fi
fi

echo
echo "  Your Pictures folder, downloaded pictures and Resolve projects were not touched."
echo "  Restart Resolve to refresh the Scripts menu."
