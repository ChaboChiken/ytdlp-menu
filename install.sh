#!/bin/bash
# Installs the "Download with yt-dlp" Firefox extension and its helper. Linux only.
# Run as your normal user; it asks for your password if it needs to change something system-wide.
# With --from-source, it installs the extension from this folder instead of the released one; not every Firefox allows that.
set -euo pipefail
cd "$(dirname "$(readlink -f "$0")")"

ID="ytdlp-menu@local"
EXT_DIR="/usr/share/mozilla/extensions/{ec8030f7-c20a-464f-9b0e-13a3a9e97384}"
# In your own folder, so that the helper can be updated from the panel.
LIB="$HOME/.local/share/ytdlp-menu"
RELEASE=https://github.com/ChaboChiken/ytdlp-menu/releases/latest/download/ytdlp-menu-signed.xpi
BIN="$HOME/.local/bin"

die() { echo "Error: $*" >&2; exit 1; }
[ "$(id -u)" -ne 0 ] || die "run this as your normal user, without sudo."

case "$(uname -m)" in
  x86_64) YTDLP=yt-dlp_linux; DENO=deno-x86_64-unknown-linux-gnu.zip ;;
  aarch64) YTDLP=yt-dlp_linux_aarch64; DENO=deno-aarch64-unknown-linux-gnu.zip ;;
  *) die "unsupported processor: $(uname -m)" ;;
esac

# --- Find Firefox, and see how it accepts the extension
firefox=""
for command in firefox-esr firefox; do
  path=$(command -v "$command") || continue
  dir=$(dirname "$(readlink -f "$path")")
  for candidate in "$dir" "/usr/lib/$command" "/usr/lib64/$command"; do
    if [ -f "$candidate/omni.ja" ]; then firefox=$candidate; break 2; fi
  done
done
[ -n "$firefox" ] || die "no regular Firefox found. The Snap and Flatpak versions are not supported."
command -v python3 >/dev/null || die "python3 is missing."
# Mozilla puts the index of this zip file at its start, which Python's own zip reader refuses.
constants=$(python3 -I - "$firefox/omni.ja" <<'PY'
import struct, sys, zlib
wanted = b"modules/AppConstants.sys.mjs"
data = open(sys.argv[1], "rb").read()
end = data.rindex(b"PK\5\6")
count, _, at = struct.unpack_from("<H2L", data, end + 10)
for _ in range(count):
    if data[at:at + 4] != b"PK\1\2":
        sys.exit("unexpected index")
    method, size = struct.unpack_from("<H8xL", data, at + 10)
    name, extra, comment = struct.unpack_from("<3H", data, at + 28)
    if data[at + 46:at + 46 + name] == wanted:
        start = struct.unpack_from("<L", data, at + 42)[0]
        start += 30 + sum(struct.unpack_from("<2H", data, start + 26))
        content = data[start:start + size]
        sys.stdout.write((zlib.decompress(content, -15) if method == 8 else content).decode())
        sys.exit()
    at += 46 + name + extra + comment
sys.exit("AppConstants is missing")
PY
) || die "could not read $firefox/omni.ja to see which extensions this Firefox accepts. Nothing was installed."
accepts() { [[ $constants == *"$1"* ]]; } # does this Firefox build have the given setting?
etc="/etc/$(basename "$firefox")"
signed=
if [ "${1-}" != --from-source ]; then
  # The newest release signed by Mozilla, which Firefox keeps up to date; else one that came with this folder.
  download=$(mktemp -d)
  if python3 -I -c 'import sys, urllib.request as r; r.urlretrieve(*sys.argv[1:])' \
      "$RELEASE" "$download/ytdlp-menu-signed.xpi" 2>/dev/null; then
    signed=$download/ytdlp-menu-signed.xpi
  else
    rm -rf "$download"
    signed=$(find "$PWD" -maxdepth 1 -name '*signed*.xpi' ! -name '*unsigned*' -print -quit)
  fi
fi
if [ -n "$signed" ]; then
  method=signed   # any Firefox
elif compgen -G "$etc/*.js" >/dev/null && accepts "MOZ_UNSIGNED_SYSTEM_SCOPE: true"; then
  method=system   # Debian
elif accepts "MOZ_UNSIGNED_APP_SCOPE: true"; then
  method=app      # Arch, CachyOS
else
  die "this Firefox ($firefox) only accepts extensions signed by Mozilla, and no signed copy could be downloaded.
The Firefox packages of Debian (firefox-esr), Arch and CachyOS work without one. Nothing was installed."
fi
echo "Using Firefox in $firefox"

# --- Programs from the distribution
missing=()
for program in curl unzip ffmpeg gifsicle; do
  command -v "$program" >/dev/null || missing+=("$program")
done
if [ ${#missing[@]} -gt 0 ]; then
  if command -v apt-get >/dev/null; then sudo apt-get install "${missing[@]}"
  elif command -v pacman >/dev/null; then sudo pacman -S --needed "${missing[@]}"
  else die "please install these first: ${missing[*]}"; fi
fi

# --- yt-dlp and Deno from their official releases, checked against the published checksums
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
fetch() { curl -fL --proto '=https' --progress-bar -o "$work/${1##*/}" "$1"; }
mkdir -p "$BIN"
release=https://github.com/yt-dlp/yt-dlp/releases/latest/download
fetch_ytdlp() { # <release file> <name in ~/.local/bin>
  if [ -e "$BIN/$2" ]; then echo "Keeping your existing $BIN/$2"; return; fi
  [ -e "$work/SHA2-256SUMS" ] || fetch "$release/SHA2-256SUMS"
  fetch "$release/$1"
  (cd "$work" && awk -v f="$1" '$2 == f' SHA2-256SUMS | sha256sum -c -)
  install -m755 "$work/$1" "$BIN/$2"
}
fetch_ytdlp yt-dlp yt-dlp
fetch_ytdlp "$YTDLP" yt-dlp-standalone
if [ -e "$BIN/deno" ] || [ -e "$HOME/.deno/bin/deno" ]; then
  echo "Keeping your existing Deno"
else
  fetch "https://github.com/denoland/deno/releases/latest/download/$DENO"
  fetch "https://github.com/denoland/deno/releases/latest/download/$DENO.sha256sum"
  (cd "$work" && sha256sum -c "$DENO.sha256sum" && unzip -q "$DENO" deno)
  install -m755 "$work/deno" "$BIN/deno"
fi

# --- Helper and extension
python3 -I - "$LIB/ytdlp_menu.py" "$ID" > "$work/ytdlp_menu.json" <<'PY'
import json, sys
print(json.dumps({"name": "ytdlp_menu", "description": "Download videos with yt-dlp", "path": sys.argv[1],
                  "type": "stdio", "allowed_extensions": [sys.argv[2]]}, indent=2))
PY
install -D -m755 extension/ytdlp_menu.py "$LIB/ytdlp_menu.py"
install -D -m644 "$work/ytdlp_menu.json" "$HOME/.mozilla/native-messaging-hosts/ytdlp_menu.json"
# Earlier installers put the helper in system folders.
old=()
for file in /usr/local/lib/ytdlp-menu /usr/lib{,64}/mozilla/native-messaging-hosts/ytdlp_menu.json; do
  if [ -e "$file" ]; then old+=("$file"); fi
done
if [ ${#old[@]} -gt 0 ]; then
  echo "Removing the old downloader from the system folders"
  sudo rm -rf "${old[@]}"
fi

# Firefox normally looks for new extensions in these folders only after an update;
# extensions.startupScanScopes makes it look at every start (8: system folder, 4: program folder).
case "$method" in
  system)
    sudo install -d -m755 "$EXT_DIR/$ID"
    sudo install -m644 extension/* "$EXT_DIR/$ID/"
    echo 'pref("extensions.startupScanScopes", 8);' > "$work/ytdlp-menu.js"
    sudo install -m644 "$work/ytdlp-menu.js" "$etc/ytdlp-menu.js"
    ;;
  app)
    python3 -I - extension "$work/$ID.xpi" <<'PY'
import pathlib, sys, zipfile
with zipfile.ZipFile(sys.argv[2], "w", zipfile.ZIP_DEFLATED) as xpi:
    for path in sorted(pathlib.Path(sys.argv[1]).iterdir()):
        xpi.write(path, path.name)
PY
    update=
    if [ -e "$firefox/browser/extensions/$ID.xpi" ]; then update=yes; fi
    sudo install -D -m644 "$work/$ID.xpi" "$firefox/browser/extensions/$ID.xpi"
    echo 'pref("extensions.startupScanScopes", 4);' > "$work/ytdlp-menu.js"
    sudo install -D -m644 "$work/ytdlp-menu.js" "$firefox/browser/defaults/preferences/ytdlp-menu.js"
    if [ -z "$update" ]; then
      # Firefox treats this folder as its own and may only start new extensions there on the second launch.
      echo "Done. Quit Firefox completely and open it again. If the button is missing, do that once more."
      exit
    fi
    ;;
  signed)
    # Earlier installers put unsigned copies in system folders. Firefox prefers the signed one in the profile, so they
    # can go once that is there; before, removing them would also make Firefox forget the settings.
    if compgen -G "$HOME/.mozilla/firefox/*/extensions/$ID.xpi" >/dev/null ||
        compgen -G "$HOME/.config/mozilla/firefox/*/extensions/$ID.xpi" >/dev/null; then
      old=()
      for file in "$EXT_DIR/$ID" "$firefox/browser/extensions/$ID.xpi" "$etc/ytdlp-menu.js" \
          "$firefox/browser/defaults/preferences/ytdlp-menu.js"; do
        if [ -e "$file" ]; then old+=("$file"); fi
      done
      if [ ${#old[@]} -gt 0 ]; then sudo rm -rf "${old[@]}"; fi
    fi
    rm -rf "$work"
    echo "Done. Firefox now asks whether to add the extension."
    exec "$path" "$(readlink -f "$signed")"
    ;;
esac
echo "Done. Quit Firefox completely and open it again."
