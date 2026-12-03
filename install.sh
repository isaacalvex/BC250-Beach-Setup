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
app_ref=11a8322d4c06c6b3e9954c6d1e2767fb1ea24179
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
if actual != "48bffa8c869ee4563ff9ce69ddd59c2222922ce6":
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
Comment=AMD BC-250 desktop diagnostics (1.0.0-alpha)
X-BC250-Beach-Setup-Revision=$app_ref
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
# Locate the actual XDG desktop and menu locations, including renamed shortcuts.
d=""
if command -v xdg-user-dir >/dev/null; then d=$(xdg-user-dir DESKTOP || true); fi
/usr/bin/python3 - "$tmp/shortcut.desktop" "$d" <<'PY'
import configparser, os, pathlib, re, sys, tempfile
home = pathlib.Path.home()
source = pathlib.Path(sys.argv[1]).read_bytes()
canonical = "bc250-beach-setup.desktop"
data_home = pathlib.Path(os.environ.get("XDG_DATA_HOME", str(home / ".local/share")))
config_home = pathlib.Path(os.environ.get("XDG_CONFIG_HOME", str(home / ".config")))
desktop = pathlib.Path(sys.argv[2]) if sys.argv[2] else None
if desktop is None:
    try:
        for line in (config_home / "user-dirs.dirs").read_text().splitlines():
            match = re.fullmatch(r'XDG_DESKTOP_DIR="([^"]+)"', line.strip())
            if match:
                desktop = pathlib.Path(match.group(1).replace("$HOME", str(home)))
                break
    except OSError:
        pass
desktop = desktop or home / "Desktop"
def belongs(path):
    if path.name == "bc250-local-emulator.desktop":
        return False
    if path.name == canonical:
        return True
    try:
        cp = configparser.ConfigParser(interpolation=None, strict=False)
        cp.optionxform = str
        cp.read_string(path.read_text(encoding="utf-8"))
        entry = cp["Desktop Entry"]
        if "--open-emulator" in entry.get("Exec", ""):
            return False
        names = [v for k, v in entry.items() if k == "Name" or k.startswith("Name[")]
        if any(re.sub(r'[^a-z0-9]', '', n.casefold()) == "bc250beachsetup" for n in names):
            return True
        return any("bc250-beach-setup" in entry.get(key, "").casefold() for key in ("Exec", "TryExec"))
    except (OSError, UnicodeError, KeyError, configparser.Error):
        return False
def replace(path, mode):
    fd, tmp = tempfile.mkstemp(prefix=".bc250-update-", dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(source)
        os.chmod(tmp, mode)
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)
    print("Shortcut updated:", path)
def update_folder(folder, mode, create=False):
    if not folder.is_dir():
        if not create:
            return
        folder.mkdir(parents=True, exist_ok=True)
    matches = [p for p in folder.glob("*.desktop") if not p.is_dir() and belongs(p)]
    if not create and not matches:
        return
    target = folder / canonical
    # Replace the official shortcut first; remove only positively matched legacy files.
    replace(target, mode)
    for path in matches:
        if path != target:
            path.unlink()
            print("Legacy shortcut removed:", path)
menu = data_home / "applications"
update_folder(menu, 0o644, True)
old_menu = home / ".local/share/applications"
if old_menu != menu:
    update_folder(old_menu, 0o644)
seen = set()
for folder in (desktop, home / "Desktop", home / "Área de Trabalho", home / "Área de trabalho"):
    if not folder.is_absolute() or folder == home or not folder.is_dir():
        continue
    resolved = folder.resolve()
    if resolved == home.resolve() or resolved in seen:
        continue
    seen.add(resolved)
    update_folder(folder, 0o755, folder == desktop)
PY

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
