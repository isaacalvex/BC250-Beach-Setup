# 🌴 BC250 Beach Setup

A local Linux readiness and diagnostic dashboard for AMD BC-250 on **CachyOS** and **Bazzite**.

![Current dashboard layout with example diagnostic data](assets/preview.svg)

*Preview reconstructed from the current interface; diagnostic values are illustrative, not a live hardware capture.*

## Install (alpha)

Review [install.sh](install.sh) before running. Requires Python 3, curl, systemd and a graphical user session. Run as your normal user, not root.

```bash
bash -c "$(curl -fsSL https://raw.githubusercontent.com/isaacalvex/BC250-Beach-Setup/main/install.sh)"
```

The installer creates a user-level systemd service, application menu entry and a desktop shortcut when a desktop directory exists. Open the application menu or visit http://127.0.0.1:8765/.

## Features

- Automatic distribution detection and distribution-specific documentation links.
- English and Portuguese interface selection.
- Local checks for kernel, AMD GPU, VRAM, GTT, Vulkan, TTM, zswap, swap, helper service and emulator.
- Game directory selection with extracted folder, ZAR and PKG recognition, including multiple-item selection.
- Local kernel log viewer.

## Limitations

This is an early alpha, not a verified game installer. No privileged system changes are performed automatically. Kernel and emulator installation, validated conversion of authorized PKG files to ZAR, full translations of diagnostic values, and game launch integration remain pending. A green indicator is not proof of game compatibility. GTA VI compatibility is not established. No game files or keys are distributed. Physical testing on both distributions is pending.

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
