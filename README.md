# BC250 Beach Setup

A terminal-first, interactive software-readiness and local-file configuration utility for AMD BC-250 on **CachyOS** and **Bazzite**.

## Install or update

Review [install.sh](install.sh) before running it as your normal user. Requires curl to fetch the installer and Python 3.9+ for the application. No Tkinter, graphical application, web server, or browser is required.

```bash
bash -c "$(curl -fsSL https://raw.githubusercontent.com/isaacalvex/BC250-Beach-Setup/main/install.sh)"
```

Then open the desktop shortcut or run:

```bash
~/.local/bin/bc250-beach-setup
```

The installer replaces old application files and recognized setup shortcuts, preserves preferences and the separate emulator shortcut, and validates downloaded Python source. On CachyOS, missing dependencies are handled using the existing package database; no forced system upgrade or database refresh. On Bazzite, missing bootstrap packages may require a new deployment, reboot and rerun.

## Run all

Select `[A]` in the terminal menu or run:

```bash
~/.local/bin/bc250-beach-setup --all
```

The interactive batch mode checks the distribution and architecture, lists missing supported packages, requests approval for one grouped package transaction, reuses saved local paths, prompts for optional Gamescope preferences and shortcut creation, and rechecks outstanding items. It stops after package failure or when a reboot is needed. It does not force a system upgrade. Kernel, bootloader, memory configuration, emulator installation and unavailable game files are not automated; incomplete checks are reported and the direct command returns a nonzero status.

## Guided setup

1. Detect distribution, kernel, AMD GPU, memory and Vulkan readiness; report missing components and unsupported configurations.
2. Select a locally installed executable, automatically filling a unique detected path.
3. Select local files using a native KDialog or Zenity chooser when available, or a paginated terminal browser. Start in Downloads (or the saved selection's parent), enter subdirectories, choose a folder or PKG/ZAR file, and confirm. No recursive discovery is run during the interactive requirements check.
4. Configure optional Gamescope settings.
5. Create a separate desktop shortcut for the local executable.

The guided process stops at an incomplete step instead of assuming success. Individual menu options let users review checks and resume. Portuguese and English are available. Detailed diagnostics remain separate.

## Package actions

After explicit confirmation, missing Vulkan tools and optional Gamescope can be installed using Pacman on CachyOS or rpm-ostree on Bazzite. Native sudo prompts are displayed directly in the terminal. No password is collected by the utility. Failed or cancelled installations do not trigger automatic system upgrades. Bazzite package layering may need a reboot before checks pass. Availability depends on the installed system and configured repositories.

## Limitations

This alpha is a readiness utility, not a verified game installer. Kernel, bootloader, memory parameters and hardware changes remain manual. No game files or keys are distributed or downloaded; no archive conversion is provided. Local executable selection does not prove compatibility or validate a binary's origin. No verified GTA VI compatibility or direct game-launch integration is claimed. Physical testing on CachyOS and Bazzite remains pending.

## Uninstall

Review and run [uninstall.sh](uninstall.sh) as your normal user.

## Development checks

```bash
python3 -m py_compile app/main.py
python3 -m unittest discover -s tests
bash -n install.sh uninstall.sh
```

### Selecting local files

Menu option `[5]` and the `[A]` workflow offer the native folder or PKG/ZAR file dialog. KDialog is preferred on KDE Plasma; Zenity is preferred on GTK desktops. These optional tools are used if installed, without adding a mandatory dependency. Headless sessions and `[T]` use the terminal directory browser. Choose a numbered directory or file; `[S]` selects the current folder, `[..]` moves up, `[D]` opens Downloads, `[H]` opens Home, `[N]` and `[P]` switch pages, `[M]` accepts a typed path, `[0]` keeps a valid saved selection, and `[V]` returns. The selected path and detected format are stored in Beach Setup preferences only; emulator-internal configuration is not modified. File names and structures do not establish game identity, integrity or compatibility.

## Update checks

Menu `[U]` queries public release metadata for the MastaG kernel and emulator package repositories, compares installed Pacman versions with published x86_64 package versions via `vercmp`, and reports configured repository servers and package ownership. These checks do not establish cryptographic provenance. On Bazzite it reports the booted deployment and the upstream Kyty release tag separately; the Arch packages and the upstream release are not interchangeable. No automatic kernel or emulator replacement is performed. The MastaG documentation calls for coordinated system upgrades and includes permissive signature settings; this utility does not change repository trust or perform partial upgrades.

Reference sources: [MastaG kernel](https://github.com/MastaG/linux-cachyos-bc250), [MastaG emulator packages](https://github.com/MastaG/bc250-emulators), [upstream Kyty](https://github.com/superkeka/KytyPS5-Native).
