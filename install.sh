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
app_ref=fff2b94e9364f752f134661ad978653fbd6d5317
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
if actual != "1545acda17123fa6c0999ec2c21c7d040391bf54":
    raise SystemExit("Downloaded source does not match the expected revision.")
PY
/usr/bin/python3 -m py_compile "$tmp/main.py"
if [[ -f "$dest/main.py" || -f "$HOME/.local/bin/bc250-beach-setup" ]]; then
  echo "Existing installation detected. Updating BC250 Beach Setup..."
else
  echo "Installing BC250 Beach Setup..."
fi

# Stage the launcher and shortcut before replacing existing files.
cat > "$tmp/launcher" <<'EOF'
#!/usr/bin/env bash
exec /usr/bin/python3 "$HOME/.local/share/bc250-beach-setup/main.py" "$@"
EOF
cat > "$tmp/shortcut.desktop" <<EOF
[Desktop Entry]
Type=Application
Name=BC250 Beach Setup
Comment=AMD BC-250 desktop diagnostics
Exec="$HOME/.local/bin/bc250-beach-setup"
Icon=utilities-system-monitor
Terminal=false
Categories=System;Utility;
EOF

# Replace each file atomically, including existing shortcuts.
replace_file() {
  local source="$1" target="$2" mode="$3" staged
  staged=$(mktemp "$(dirname "$target")/.bc250-update.XXXXXX")
  if ! install -m "$mode" "$source" "$staged"; then
    rm -f "$staged"
    return 1
  fi
  if ! mv -fT -- "$staged" "$target"; then
    rm -f "$staged"
    return 1
  fi
}

# Stop only the retired web service, never unrelated user services.
if command -v systemctl >/dev/null; then
  systemctl --user disable --now bc250-beach-setup.service 2>/dev/null || true
fi
rm -f "$HOME/.config/systemd/user/bc250-beach-setup.service" "$dest/index.html"
if command -v systemctl >/dev/null; then systemctl --user daemon-reload 2>/dev/null || true; fi

replace_file "$tmp/main.py" "$dest/main.py" 644
replace_file "$tmp/launcher" "$HOME/.local/bin/bc250-beach-setup" 755
desktop="$HOME/.local/share/applications/bc250-beach-setup.desktop"
replace_file "$tmp/shortcut.desktop" "$desktop" 644

# Update the configured desktop and any existing shortcuts from previous
# installations in the standard English or Portuguese desktop directories.
d=""
if command -v xdg-user-dir >/dev/null; then d=$(xdg-user-dir DESKTOP || true); fi
if [[ -z "$d" ]]; then d="$HOME/Desktop"; fi
for folder in "$d" "$HOME/Desktop" "$HOME/Área de Trabalho"; do
  [[ -n "$folder" && "$folder" != "$HOME" && -d "$folder" ]] || continue
  shortcut="$folder/bc250-beach-setup.desktop"
  if [[ "$folder" == "$d" || -e "$shortcut" || -L "$shortcut" ]]; then
    replace_file "$tmp/shortcut.desktop" "$shortcut" 755
  fi
done

if command -v update-desktop-database >/dev/null; then
  update-desktop-database "$HOME/.local/share/applications" >/dev/null 2>&1 || true
fi
if command -v kbuildsycoca6 >/dev/null; then
  kbuildsycoca6 >/dev/null 2>&1 || true
elif command -v kbuildsycoca5 >/dev/null; then
  kbuildsycoca5 >/dev/null 2>&1 || true
fi
printf '%s\n' "$app_ref" > "$dest/installed-revision"
echo "Installed/updated successfully. Existing preferences were preserved."
echo "If BC250 Beach Setup is open, close and reopen it to load the updated version."
