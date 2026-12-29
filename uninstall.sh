#!/bin/bash
# Removes the extension and its helper. Leaves yt-dlp and Deno in ~/.local/bin, and your downloads.
set -euo pipefail
sudo rm -rf "/usr/share/mozilla/extensions/{ec8030f7-c20a-464f-9b0e-13a3a9e97384}/ytdlp-menu@local" /usr/local/lib/ytdlp-menu
sudo rm -f /usr/lib/mozilla/native-messaging-hosts/ytdlp_menu.json /usr/lib64/mozilla/native-messaging-hosts/ytdlp_menu.json \
  /etc/firefox-esr/ytdlp-menu.js /etc/firefox/ytdlp-menu.js
for firefox in /usr/lib/firefox /usr/lib64/firefox /usr/lib/firefox-esr; do
  sudo rm -f "$firefox/browser/extensions/ytdlp-menu@local.xpi" "$firefox/browser/defaults/preferences/ytdlp-menu.js"
done
rm -f "$HOME/.mozilla/native-messaging-hosts/ytdlp_menu.json"
rm -rf "$HOME/.local/share/ytdlp-menu" "$HOME/.cache/ytdlp-menu" "$HOME/.local/state/ytdlp-menu-jobs"
rm -f "$HOME/.local/state/ytdlp-menu-statistics.json" "$HOME/.local/state/ytdlp-menu.log" "$HOME/.local/state/ytdlp-menu-folder"
echo "Removed. Restart Firefox. If the extension is still listed in about:addons, remove it there.
yt-dlp, yt-dlp-standalone and deno are still in ~/.local/bin."
