#!/bin/bash
# PictureFetch installer (macOS)
#   ./install.sh          ask before installing anything
#   ./install.sh --yes    answer "yes" to every question
set -euo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
SRC="$HERE/src/PictureFetch.py"
SCRIPTS_DIR="$HOME/Library/Application Support/Blackmagic Design/DaVinci Resolve/Fusion/Scripts/Utility"

ASSUME_YES=0
case "${1:-}" in -y|--yes) ASSUME_YES=1 ;; esac

bold() { printf "\n\033[1m%s\033[0m\n" "$*"; }
ok()   { printf "  \033[32m✓\033[0m %s\n" "$*"; }
warn() { printf "  \033[33m!\033[0m %s\n" "$*"; }
err()  { printf "  \033[31m✗\033[0m %s\n" "$*"; }
ask()  {
    if [[ $ASSUME_YES == 1 ]]; then return 0; fi
    local reply
    read -r -p "    $1 [y/N] " reply
    [[ "$reply" =~ ^[Yy]$ ]]
}

[[ "$(uname)" == "Darwin" ]] || { err "PictureFetch only runs on macOS."; exit 1; }
[[ -f "$SRC" ]] || { err "Can't find src/PictureFetch.py. Run this script from the PictureFetch folder."; exit 1; }

# Homebrew's folders aren't always on PATH in a fresh Terminal.
export PATH="/opt/homebrew/bin:/usr/local/bin:$PATH"

printf "\033[1mPictureFetch installer\033[0m  (web pictures → DaVinci Resolve timeline)\n"

# ---------------------------------------------------------------- 1. Resolve
bold "1. DaVinci Resolve"
if ls -d /Applications/DaVinci\ Resolve* >/dev/null 2>&1; then
    ok "DaVinci Resolve found"
else
    warn "DaVinci Resolve wasn't found in /Applications. Install it first (or ignore this if it lives somewhere else)."
fi

# ---------------------------------------------------------------- 2. Python
bold "2. Python 3 (Resolve uses it to run PictureFetch)"
versions=""
for v in /Library/Frameworks/Python.framework/Versions/3.*; do
    if [[ -d "$v" ]]; then versions+="$(basename "$v") "; fi
done
if [[ -n "$versions" ]]; then
    ok "Python found: $versions"
else
    ok "No python.org Python, which is fine on Resolve 21.1 or newer (it brings its own)."
    warn "On an older Resolve, install Python 3 from https://www.python.org/downloads/macos/ and restart Resolve."
fi

# ---------------------------------------------------------------- 3. Tools
bold "3. Picture tools"
if [[ -x /usr/bin/curl ]]; then ok "curl found (built into macOS)"; else err "curl is missing from /usr/bin"; fi
BREW="$(command -v brew || true)"
if command -v ffmpeg >/dev/null 2>&1 && command -v ffprobe >/dev/null 2>&1; then
    ok "ffmpeg found ($(command -v ffmpeg))"
else
    err "ffmpeg is missing (PictureFetch uses it to check transparency, make thumbnails and convert pictures)"
    if [[ -n "$BREW" ]]; then
        if ask "Install ffmpeg with Homebrew now?"; then
            brew install ffmpeg
            ok "installed ffmpeg"
        else
            warn "Skipped. Install later with:  brew install ffmpeg"
        fi
    else
        err "Homebrew isn't installed. Get it from https://brew.sh, then run:  brew install ffmpeg"
    fi
fi

# ---------------------------------------------------------------- 4. Plugin
bold "4. Install the plugin"
mkdir -p "$SCRIPTS_DIR"
cp "$SRC" "$SCRIPTS_DIR/PictureFetch.py"
ok "Copied to: $SCRIPTS_DIR/PictureFetch.py"

bold "Done!"
echo "  In DaVinci Resolve open:  Workspace ▸ Scripts ▸ PictureFetch"
echo "  If it isn't listed yet, restart Resolve."
