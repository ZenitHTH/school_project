# Cross-Platform Desktop Packaging (`packaging/` & `.github/workflows/`)

## 1. Overview
The project distributes standalone desktop executables and native OS installers across four platforms:
1. **Windows**: Portable `.exe` and Inno Setup `Setup.exe` built on `windows-latest`.
2. **macOS**: Portable `.app` bundle, `.zip`, and Apple `.dmg` disk image built via native `hdiutil` on `macos-latest`.
3. **Ubuntu / Debian Linux**: Portable `.tar.gz` and `.deb` package built via `dpkg-deb` on `ubuntu-24.04`.
4. **Fedora / RHEL Linux**: Portable `.tar.gz` and `.rpm` package built via containerized `rpmbuild` on `fedora:latest`.

---

## 2. PyInstaller Spec Files
Each app has a unified cross-platform spec file:
- `packaging/student_management.spec`
- `packaging/librarian_management.spec`
- `packaging/booth_app.spec`

### Bundled Asset Requirements:
1. **Common QML library**: `('../apps/common_qml/*.qml', 'apps/common_qml')`, `('../apps/common_qml/*.js', 'apps/common_qml')`, and `('../apps/common_qml/qmldir', 'apps/common_qml')`.
2. **Built-in Fonts**: `('../apps/common_qml/fonts/*', 'apps/common_qml/fonts')` ensuring Thai and system fonts (Noto Sans Thai, TH Sarabun New, Tahoma, Sukhumvit Set) work out-of-the-box on clean client machines without OS font installation.
3. **Application Icons**: `('../assets/icons/*.png', 'assets/icons')`, plus platform-native executable/bundle icons (`EXE(..., icon=...)` `.ico`/`.png` and `BUNDLE(..., icon=...)` `.icns`) generated from `assets/icons/{boothapp,librarianmanagement,studentmanagement}.svg` and applied at runtime via `core/shared/mock_qt.py` (`apply_app_icon()`).
4. **Local components, views & dialogs**: E.g. `('../apps/librarian_management_app/qml/components/*.qml', 'apps/librarian_management_app/qml/components')`, `('../apps/*/qml/views/*.qml', ...)`, and `dialogs/*.qml` (regression-guarded by `tests/test_spec_exclusions.py::test_pyinstaller_specs_bundle_all_qml_assets`).
5. **Database migrations**: `('../data/migrations/*.sql', 'data/migrations')`.
6. **PyThaiNLP Corpus Data (`librarian_management.spec` only)**: `collect_all('pythainlp')` bundles `pythainlp` corpus/dictionary files so Thai `newmm` word-boundary wrapping works in frozen barcode label exports.

---

## 3. Native Setup Installers (`packaging/installers/`)
- **Debian / Ubuntu (`.deb`)**:
  - Script: `packaging/installers/deb/build_deb.sh`
  - Installs to `/usr/lib/<app>`, creates symlink in `/usr/bin/<app>`, installs `256x256` icon to `/usr/share/icons/hicolor/256x256/apps/<app>.png`, and installs desktop launcher (`Icon=<app>`) in `/usr/share/applications/<app>.desktop`.
  - **Librarian LAN Firewall (`librarianmanagement` only)**: Emits executable (`0755`) `DEBIAN/postinst` (`configure` allows `8765/tcp` and `8766/udp` via `ufw`/`firewall-cmd` with `|| true`) and `DEBIAN/prerm` (`remove|purge` guard only so upgrades retain rules). `studentmanagement` and `boothapp` emit neither.
- **Fedora / RHEL (`.rpm`)**:
  - Script: `packaging/installers/rpm/build_rpm.sh`
  - Generates RPM spec and runs `rpmbuild` inside Fedora container. Installs to `/usr/lib/<app>`, symlinks to `/usr/bin/<app>`, installs `256x256` hicolor icon, and sets up `.desktop` (`Icon=<app>`).
  - **Librarian LAN Firewall (`librarianmanagement` only)**: Emits `%post` (`8765/tcp` and `8766/udp` allow with `|| true`) and `%postun` (`if [ "$1" -eq 0 ]` guard so `rpm -U` upgrades keep rules). `studentmanagement` and `boothapp` emit neither.
  - Sanitizes pre-release versions containing hyphens (`RPM_VERSION="${VERSION//-/\~}"`) to conform to RPM spec version constraints.
- **Windows (`setup.exe`)**:
  - Script: `packaging/installers/windows/installer.iss`
  - Built with Inno Setup CLI (`iscc`). Provides Start Menu shortcut, Desktop icon toggle, optional `#ifdef AppIcon` (`SetupIconFile={#AppIcon}` via `/DAppIcon=...`), and clean Windows uninstaller.
  - **Librarian LAN Firewall (`LibrarianManagement` only)**: `.github/workflows/release.yml` passes `/DEnableLanFirewall=1` exclusively for `LibrarianManagement`, setting `PrivilegesRequired=admin` and registering idempotent `[Run]`/`[UninstallRun]` `netsh.exe advfirewall` rules (`8765/tcp`, `8766/udp`, `profile=private,domain`). `StudentManagement` and `BoothApp` stay `PrivilegesRequired=lowest`.
  - Generates unique per-application `AppId={{C78DFE32-0941-4E7B-BFA6-92AE8997321F}-{#AppName}` so multiple SMTE apps installed on the same machine do not overwrite each other's registry keys.
- **macOS (`.dmg`)**:
  - Script: `packaging/installers/macos/create_dmg.sh`
  - Built with native Apple `hdiutil` (UDZO compressed format) with drag-to-Applications folder symlink (retained over unsigned `.pkg` to avoid Gatekeeper friction; macOS Application Firewall is off by default and auto-prompts once if enabled).

---

## 4. Runtime Environment Fixes (`apps/common_linux_env.py`)
To prevent Qt QML font crashes, missing Wayland/X11 platform plugins, or GLX/OpenGL failures on older Intel iGPUs:
- Automatically sets `LIBGL_ALWAYS_SOFTWARE="1"` and `QT_QUICK_BACKEND="software"` on Linux when not overridden.
- Configures `QQuickWindow.setGraphicsApi(QSGRendererInterface.GraphicsApi.Software)` to ensure immediate software rasterization fallback.
- Clears `GIO_MODULE_DIR` in frozen bundles to avoid GLib/GIO symbol collisions with host libraries.

---

## 5. GitHub Actions Pipeline & Git Branch Strategy (`.github/workflows/`)
The repository separates test-only CI on `dev` from release publishing on `main`:
1. **Test-Only CI Pipeline (`.github/workflows/ci.yml`, `CI (Test & Build)`)**:
   - Triggers on `push` to `dev`, `pull_request` to `dev`/`main`, and manual `workflow_dispatch` (read-only permissions; zero `tags` or release publishing).
   - `test` (`ubuntu-24.04`) runs headless `QT_QPA_PLATFORM=offscreen pytest -q`, then gates `build-windows`, `build-linux`, and `build-macos` (7-day artifact retention).
   - `build-windows` runs a live silent install/uninstall test of `LibrarianManagement-Setup-*.exe` (`C:\smte-lib`) verifying `SMTE Librarian LAN HTTP` and `SMTE Librarian LAN Discovery` `netsh` firewall rules are added and cleanly removed; `build-linux` verifies `dpkg -I`/`dpkg -c` (`postinst`, `prerm`, `hicolor` icon, `.desktop`) on `librarianmanagement_*.deb`.
2. **Main & Tag Release Pipeline (`.github/workflows/release.yml`)**:
   - Triggers exclusively on `push` to `main`, semantic version tags (`v*.*.*`), or manual `workflow_dispatch`.
   - Single version source of truth: `VERSION` file and `core/shared/version.py` (`APP_VERSION`), synchronized across `installer.iss`, `build_deb.sh`, `build_rpm.sh`, `create_dmg.sh`, PyInstaller `.spec` bundles, and `QGuiApplication.setApplicationVersion`.
   - `test` job runs headless `pytest` on Python 3.12 (preventing Shiboken refcount decref issues on `None`) and resolves `outputs.version` and `outputs.tag` (`v<VERSION>`) once for all downstream build jobs.
   - Builds native OS installers only (no duplicate raw binaries): Windows (`*-Setup-<ver>.exe`), macOS (`*-<ver>.dmg`), Debian/Ubuntu (`*_<ver>_amd64.deb`), and Fedora/RHEL (`*-<ver>-1.*.rpm`).
   - Cleans stale tags/releases before publishing versioned release `v<VERSION>` with structured download table (`RELEASE_NOTES.md`) and `SHA256SUMS.txt`.

## 6. Single-Command Version Management (`scripts/bump_version.py`)
To bump or set the release version:
```bash
python scripts/bump_version.py patch      # e.g. 1.1.1 -> 1.1.2
python scripts/bump_version.py minor      # e.g. 1.1.1 -> 1.2.0
python scripts/bump_version.py major      # e.g. 1.1.1 -> 2.0.0
python scripts/bump_version.py 1.1.3      # Explicit version
```
- **Duplicate Tag Protection**: Inspects `git tag --list` and aborts if `v<version>` already exists, preventing duplicate/corrupted GitHub Releases.
- **One-Touch Sync**: Automatically syncs `VERSION` and `packaging/installers/windows/installer.iss` (`#define AppVersion`). All packaging scripts read dynamically from `VERSION`.


