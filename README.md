# 🌴 BC250 Beach Setup

A native Linux desktop readiness and diagnostic application for AMD BC-250 on **CachyOS** and **Bazzite**.


![Redesigned desktop interface preview](assets/preview.svg)

*Illustrative reconstruction of an earlier dashboard layout; not a live screenshot. Version 0.6 redesigns the native interface with rounded controls, softer panels, system typography, responsive hardware cards and guided navigation.*

## Install (alpha)

Review [install.sh](install.sh) before running. Requires curl to download the installer and a graphical user session. Python 3 and Tcl/Tk are checked before app installation, including an actual import and Tcl initialization. On CachyOS, only missing or broken dependencies are installed or repaired using existing package databases (review the pacman prompt). No automatic system upgrade or repository refresh is performed. If dependency versions are incompatible, installation stops and reports the error. On Bazzite, missing RPM packages are layered with rpm-ostree and require rebooting and rerunning the installer; existing but broken dependencies are reported rather than silently overridden. Run as your normal user, not root.

```bash
bash -c "$(curl -fsSL https://raw.githubusercontent.com/isaacalvex/BC250-Beach-Setup/main/install.sh)"
```

The same command installs or updates the application. Existing application files, launcher and desktop/menu shortcuts are replaced after source integrity and syntax checks. The installer removes the legacy web service and refreshes desktop menu caches when supported. Saved language, path and launch profile preferences are preserved; the separate emulator shortcut is not removed during app updates. Close and reopen any running instance to load the update. No browser or local HTTP server is required.

## Features

- Automatic distribution detection and distribution-specific documentation links.
- English and Portuguese interface selection.
- Local checks for kernel, AMD GPU, VRAM, GTT, Vulkan, TTM, zswap, swap, helper service and emulator.
- Game directory selection with extracted folder, ZAR and PKG recognition, including multiple-item selection.
- Physical CPU core and logical thread counts; GPU CU count when unambiguously reported by the driver.
- Numbered setup steps with Previous/Next navigation; Diagnostics and Settings are separate utilities at the bottom.
- Correction buttons for pending checks, plus a batch resolution dialog with per-item progress, read-only output, and system-managed authentication.
- On CachyOS, batch repair can install missing Vulkan tools and optional Gamescope using the existing package databases, after user approval. Other checks remain manual where a validated automatic action is unavailable. Bazzite batch repair currently reports manual actions. A graphical Polkit authentication agent is required for batch package installation. No passwords are captured.
- Automatically populate and persist an unambiguously detected local emulator executable; preserve explicit paths.
- Separate local emulator and game paths, optional Gamescope resolution/refresh/fullscreen preferences, and a separate emulator desktop shortcut.
- Compact hardware summary, flat requirements list with clear Ready/Pending/Info labels, rounded action buttons and collapsible operation log.
- Native folder and file picker.

## Limitations

This is an early alpha, not a verified game installer. No privileged system changes are performed automatically. Kernel and emulator installation, validated conversion of authorized PKG files to ZAR, full translations of diagnostic values, and game launch integration remain pending. A green indicator is not proof of game compatibility. GTA VI compatibility is not established. No game files or keys are distributed. Physical testing on both distributions is pending. Hardware unlock automation is not implemented; the 40-CU target is optional, and unavailable topology readings are not evidence of a locked device.

## Uninstall

Review and run [uninstall.sh](uninstall.sh) as your normal user.

## Development tests

```bash
python3 -m unittest discover -s tests
bash -n install.sh uninstall.sh
```

## Upstream references

- [MastaG kernel](https://github.com/MastaG/linux-cachyos-bc250)
- [MastaG emulator packages](https://github.com/MastaG/bc250-emulators)
- [KytyPS5-Native](https://github.com/MastaG/KytyPS5-Native)
- [Decky](https://decky.xyz/)
