#!/usr/bin/env bash
set -euo pipefail
command -v python3 >/dev/null || { echo "Python 3 is required"; exit 1; }
command -v curl >/dev/null || { echo "curl is required"; exit 1; }
. /etc/os-release
case "${ID:-} ${NAME:-}" in *cachyos*|*CachyOS*|*bazzite*|*Bazzite*) ;; *) echo "Unsupported distribution"; exit 1;; esac
if ! /usr/bin/python3 -c "import tkinter" >/dev/null 2>&1; then
  echo "Tkinter missing. Installing the distribution-specific dependency..."
  case "${ID:-} ${NAME:-}" in
    *bazzite*|*Bazzite*)
      sudo rpm-ostree install --idempotent python3-tkinter
      if ! /usr/bin/python3 -c "import tkinter" >/dev/null 2>&1; then
        echo "Reboot to activate the new deployment, then run this installer again."
        exit 0
      fi
      ;;
    *cachyos*|*CachyOS*)
      sudo pacman -S --needed tk
      ;;
  esac
fi
/usr/bin/python3 -c "import tkinter" || { echo "Tkinter is still unavailable."; exit 1; }
base=https://raw.githubusercontent.com/isaacalvex/BC250-Beach-Setup/main
dest="$HOME/.local/share/bc250-beach-setup"
mkdir -p "$dest" "$HOME/.local/bin" "$HOME/.local/share/applications" "$HOME/.config/systemd/user"
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
for f in main.py; do curl --fail --silent --show-error --location "$base/app/$f" -o "$tmp/$f"; done
/usr/bin/python3 -m py_compile "$tmp/main.py"
if command -v systemctl >/dev/null; then
  systemctl --user disable --now bc250-beach-setup.service 2>/dev/null || true
fi
rm -f "$HOME/.config/systemd/user/bc250-beach-setup.service" "$dest/index.html"
if command -v systemctl >/dev/null; then systemctl --user daemon-reload 2>/dev/null || true; fi
install -m 644 "$tmp/main.py" "$dest/"
cat > "$HOME/.local/bin/bc250-beach-setup" <<'EOF'
#!/usr/bin/env bash
exec /usr/bin/python3 "$HOME/.local/share/bc250-beach-setup/main.py" "$@"
EOF
chmod +x "$HOME/.local/bin/bc250-beach-setup"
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
echo "Installed. Open BC250 Beach Setup from your application menu."
