#!/usr/bin/env bash
set -euo pipefail
cd -- "$(dirname -- "$0")"
plugins="$HOME/homebrew/plugins"
dest="$plugins/decky-screen-off"
test -d "$plugins"
sudo install -d -m 755 "$dest/dist"
sudo install -m 644 main.py package.json plugin.json "$dest/"
sudo install -m 644 dist/index.js "$dest/dist/"
sudo systemctl restart plugin_loader.service
sudo systemctl is-active --quiet plugin_loader.service
echo "Screen Off 外掛已安裝，Decky 服務已重新啟動。"
