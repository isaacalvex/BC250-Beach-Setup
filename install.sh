#!/usr/bin/env bash
set -euo pipefail
if (( EUID == 0 )); then echo "Run as your normal desktop user, not root."; exit 1; fi
. /etc/os-release
case "${ID:-} ${NAME:-}" in
  *bazzite*|*Bazzite*) distro=bazzite ;;
  *cachyos*|*CachyOS*) distro=cachyos ;;
  *) echo "Unsupported distribution"; exit 1 ;;
esac
echo "BC250 Beach Setup | dependency bootstrap | $distro"
python_ok() { /usr/bin/python3 -c 'import sys; assert sys.version_info >= (3, 9); import tkinter, _tkinter; tkinter.Tcl()' >/dev/null 2>&1; }
if ! python_ok || ! command -v curl >/dev/null; then
  echo "Python, Tcl/Tk or curl missing or broken. Checking system packages..."
  case "$distro" in
    cachyos)
      packages=()
      if ! /usr/bin/python3 -c 'import sys; assert sys.version_info >= (3, 9)' >/dev/null 2>&1; then
        packages+=(python)
      fi
      if ! python_ok; then
        packages+=(tk tcl)
      fi
      if ! command -v curl >/dev/null; then packages+=(curl); fi
      if (( ${#packages[@]} )); then
        echo "Installing or repairing only: ${packages[*]}"
        echo "No system upgrade or repository refresh will be performed."
        if ! sudo pacman -S "${packages[@]}"; then
          echo "Dependency installation failed. Your package databases or installed versions may be incompatible."
          echo "No automatic system upgrade will be attempted."
          exit 1
        fi
      fi
      ;;
    bazzite)
      packages=()
      for pkg in python3 python3-tkinter curl; do
        rpm -q "$pkg" >/dev/null 2>&1 || packages+=("$pkg")
      done
      if (( ${#packages[@]} )); then
        sudo rpm-ostree install --idempotent "${packages[@]}"
        echo "Reboot into the new deployment and rerun this installer."
        exit 0
      else
        echo "Dependencies are registered but Python/Tk is not functional. Check rpm-ostree status and system updates."
        /usr/bin/python3 -c 'import tkinter; tkinter.Tcl()' || true
        exit 1
      fi
      ;;
  esac
fi
if ! python_ok; then
  echo "Python/Tk verification failed after dependency installation."
  /usr/bin/python3 -c 'import tkinter; tkinter.Tcl()' || true
  exit 1
fi
command -v curl >/dev/null || { echo "curl unavailable"; exit 1; }
echo "Python and Tcl/Tk verified."
app_ref=c6e9d40d291b26f4aec4cacbf1c87abdbb1d09f4
base="https://raw.githubusercontent.com/isaacalvex/BC250-Beach-Setup/$app_ref"
echo "Downloading application revision $app_ref"
dest="$HOME/.local/share/bc250-beach-setup"
mkdir -p "$dest" "$HOME/.local/bin" "$HOME/.local/share/applications" "$HOME/.config/systemd/user"
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
for f in main.py; do curl --fail --silent --show-error --location "$base/app/$f" -o "$tmp/$f"; done
/usr/bin/python3 - "$tmp/main.py" <<'PY'
import hashlib, pathlib, sys
data = pathlib.Path(sys.argv[1]).read_bytes()
actual = hashlib.sha1(b"blob " + str(len(data)).encode() + b"\x00" + data).hexdigest()
if actual != "56d2205d4f35a4d82aed1e02fe20609d1cd112d6":
    raise SystemExit("Downloaded source does not match the expected revision.")
PY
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
