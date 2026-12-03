#!/usr/bin/env bash
set -euo pipefail
command -v python3 >/dev/null || { echo "Python 3 is required"; exit 1; }
command -v curl >/dev/null || { echo "curl is required"; exit 1; }
command -v systemctl >/dev/null || { echo "systemd is required"; exit 1; }
. /etc/os-release
case "${ID:-} ${NAME:-}" in *cachyos*|*CachyOS*|*bazzite*|*Bazzite*) ;; *) echo "Unsupported distribution"; exit 1;; esac
base=https://raw.githubusercontent.com/isaacalvex/BC250-Beach-Setup/main
dest="$HOME/.local/share/bc250-beach-setup"
mkdir -p "$dest" "$HOME/.local/bin" "$HOME/.local/share/applications" "$HOME/.config/systemd/user"
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
for f in main.py index.html; do curl --fail --silent --show-error --location "$base/app/$f" -o "$tmp/$f"; done
python3 -m py_compile "$tmp/main.py"
install -m 644 "$tmp/main.py" "$tmp/index.html" "$dest/"
cat > "$HOME/.local/bin/bc250-beach-setup" <<'EOF'
#!/usr/bin/env bash
systemctl --user start bc250-beach-setup.service && xdg-open http://127.0.0.1:8765/
EOF
chmod +x "$HOME/.local/bin/bc250-beach-setup"
cat > "$HOME/.config/systemd/user/bc250-beach-setup.service" <<'EOF'
[Unit]
Description=BC250 Beach Setup local dashboard
[Service]
ExecStart=/usr/bin/env python3 %h/.local/share/bc250-beach-setup/main.py
Restart=on-failure
NoNewPrivileges=yes
[Install]
WantedBy=default.target
EOF
desktop="$HOME/.local/share/applications/bc250-beach-setup.desktop"
cat > "$desktop" <<EOF
[Desktop Entry]
Type=Application
Name=BC250 Beach Setup
Exec="$HOME/.local/bin/bc250-beach-setup"
Icon=utilities-system-monitor
Terminal=false
Categories=System;Utility;
EOF
if command -v xdg-user-dir >/dev/null; then d=$(xdg-user-dir DESKTOP); else d="$HOME/Desktop"; fi
if [[ -n "$d" && "$d" != "$HOME" && -d "$d" ]]; then install -m 755 "$desktop" "$d/bc250-beach-setup.desktop"; fi
systemctl --user daemon-reload
systemctl --user enable --now bc250-beach-setup.service
echo "Installed. Open BC250 Beach Setup from your application menu or visit http://127.0.0.1:8765/"
