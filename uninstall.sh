#!/usr/bin/env bash
set -euo pipefail
systemctl --user disable --now bc250-beach-setup.service || true
rm -f "$HOME/.config/systemd/user/bc250-beach-setup.service" "$HOME/.local/bin/bc250-beach-setup" "$HOME/.local/share/applications/bc250-beach-setup.desktop"
if command -v xdg-user-dir >/dev/null; then d=$(xdg-user-dir DESKTOP); else d="$HOME/Desktop"; fi
if [[ -n "$d" && "$d" != "$HOME" ]]; then rm -f "$d/bc250-beach-setup.desktop"; fi
rm -f "$HOME/.local/share/bc250-beach-setup/main.py" "$HOME/.local/share/bc250-beach-setup/index.html"
systemctl --user daemon-reload || true
