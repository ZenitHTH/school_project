---
owners:
  - launcher.py
  - VERSION
  - core/shared/version.py
  - core/shared/qt_compat.py
  - core/shared/mock_qt.py
  - apps/common_linux_env.py
  - packaging/student_management.spec
  - packaging/librarian_management.spec
  - packaging/booth_app.spec
  - packaging/installers/deb/build_deb.sh
  - packaging/installers/rpm/build_rpm.sh
  - packaging/installers/macos/create_dmg.sh
  - packaging/installers/windows/installer.iss
  - .github/workflows/ci.yml
  - .github/workflows/release.yml
  - scripts/bump_version.py
tests:
  - tests/test_spec_exclusions.py
  - tests/test_installer_firewall.py
  - tests/test_linux_env.py
  - tests/test_bundled_fonts.py
  - tests/test_version_bump.py
last_synced: d995b7f
---

# Cross-Platform Desktop Packaging (`packaging/` & `.github/workflows/`)

## 1. Overview
The project distributes three standalone desktop executables and native OS installers across four platforms, plus a dev/source launcher (`launcher.py`) that exposes both CLI (`student` / `librarian` / `booth`) and a small Qt Widgets app selector:
1. **Windows**: Portable `.exe` (`onedir` bundle) and Inno Setup `Setup.exe` built on `windows-latest`.
2. **macOS**: Portable `.app` bundle and compressed Apple `.dmg` disk image built via native `hdiutil` on `macos-latest`.
3. **Ubuntu / Debian Linux**: `.deb` package built via `dpkg-deb` on `ubuntu-24.04`.
4. **Fedora / RHEL Linux**: `.rpm` package built via containerized `rpmbuild` on `fedora:latest`.

---

## 2. PyInstaller Spec Files
Each app has a unified cross-platform spec file:
- `packaging/student_management.spec`
- `packaging/librarian_management.spec`
- `packaging/booth_app.spec`

### Bundled Asset Requirements
1. **Version File**: `('../VERSION', '.')` read at build time into `APP_VERSION` (used for macOS `BUNDLE(..., version=APP_VERSION)`).
2. **Common QML Library**: `('../apps/common_qml/*.qml', 'apps/common_qml')`, `('../apps/common_qml/*.js', 'apps/common_qml')`, and `('../apps/common_qml/qmldir', 'apps/common_qml')` — see [[wiki/apps/common-qml|Common QML Components Library]].
3. **Built-in Fonts**: `('../apps/common_qml/fonts/*', 'apps/common_qml/fonts')` ensuring Thai and system fonts (`Noto Sans Thai`, `TH Sarabun New`, `TH Sarabun`, `Tahoma`, `Sukhumvit Set`) work out-of-the-box without OS font installation.
4. **Application Icons**: `('../assets/icons/*.png', 'assets/icons')`, plus platform-native `EXE(..., icon=...)` (`.ico` on Windows, `.png` elsewhere) and `BUNDLE(..., icon=...)` (`.icns` on macOS) generated from `assets/icons/{boothapp,librarianmanagement,studentmanagement}.svg` and applied at runtime via `core/shared/qt_compat.py` (`apply_app_icon()`, with `core/shared/mock_qt.py` kept as a backward-compatible re-export shim).
5. **Local QML Assets**:
   - `student_management.spec`: `qml/*.qml`, `qml/views/*.qml`, `qml/dialogs/*.qml`
   - `librarian_management.spec`: `qml/*.qml`, `qml/components/*.qml`, `qml/views/*.qml`, `qml/dialogs/*.qml`
   - `booth_app.spec`: `qml/*.qml`
   - Regression-guarded by `tests/test_spec_exclusions.py::test_pyinstaller_specs_bundle_all_qml_assets`.
6. **Database Migrations**: `('../data/migrations/*.sql', 'data/migrations')` — see [[wiki/database/schema|SQLite Schema & Migrations]].
7. **PyThaiNLP Corpus Data (`librarian_management.spec` only)**:
   - `datas`: `collect_data_files('pythainlp.corpus', includes=['words_th.txt'])`
   - `hiddenimports`: `['sqlite3'] + collect_submodules('pythainlp.tokenize')`
   - Powers Thai `newmm` word-boundary wrapping in frozen barcode label exports — see [[wiki/services/isbn-and-barcode|ISBN & Barcode Label Services]].
8. **Binary Hygiene & Linux `EXCLUDE_BINARIES`**:
   - All 3 specs set `upx=False`, `console=False`, `strip=not sys.platform.startswith('win')`, and `excludes=['pytest', 'tkinter', 'unittest']`.
   - On Linux (`sys.platform.startswith("linux")`), all 3 specs strip `("libglib", "libgio", "libgobject", "libgmodule")` from `a.binaries` so frozen builds link host GLib/GIO rather than crashing with `undefined symbol: g_task_set_static_name`.

---

## 3. Native Setup Installers (`packaging/installers/`)
All four installers read the default version dynamically from `VERSION` (or take it via CLI argument / `/DAppVersion=`).

| Installer | Script | Install Layout & Icons | LAN Firewall (`LibrarianManagement` only) |
|---|---|---|---|
| **Debian / Ubuntu (`.deb`)** | `packaging/installers/deb/build_deb.sh` | `/usr/lib/<pkg>`, symlink `/usr/bin/<pkg>`, `256x256` icon `/usr/share/icons/hicolor/256x256/apps/<pkg>.png`, `.desktop` entry (`Icon=<pkg>`); sanitizes `-` -> `~` in `DEB_VERSION` | Emits `0755` `DEBIAN/postinst` (`configure`: allows `8765/tcp`, `8766/udp` via `ufw`/`firewall-cmd` with `\|\| true`) and `DEBIAN/prerm` (`remove\|purge` guard so upgrades keep rules) |
| **Fedora / RHEL (`.rpm`)** | `packaging/installers/rpm/build_rpm.sh` | `/usr/lib/<pkg>`, symlink `/usr/bin/<pkg>`, `256x256` hicolor icon, `.desktop` entry; sanitizes `-` -> `~` in `RPM_VERSION` | Emits `%post` (`8765/tcp`, `8766/udp` via `firewall-cmd`/`ufw` with `\|\| true`) and `%postun` (`if [ "$1" -eq 0 ]` upgrade guard) |
| **Windows (`Setup.exe`)** | `packaging/installers/windows/installer.iss` | Inno Setup (`iscc`), unique `AppId={{C78DFE32-0941-4E7B-BFA6-92AE8997321F}-{#AppName}`, Start Menu + optional Desktop icon, optional `/DAppIcon=...` | With `/DEnableLanFirewall=1` (passed only for `LibrarianManagement`), sets `PrivilegesRequired=admin` and idempotent `[Run]`/`[UninstallRun]` `netsh.exe advfirewall` rules (`8765/tcp`, `8766/udp`, `profile=private,domain`); other apps stay `PrivilegesRequired=lowest` |
| **macOS (`.dmg`)** | `packaging/installers/macos/create_dmg.sh` | Native `hdiutil` UDZO compressed image with `.app` bundle + `/Applications` symlink | None (macOS Application Firewall is off by default and auto-prompts once if enabled) |

For the wire protocol using ports `8765/tcp` and `8766/udp`, see [[wiki/architecture/lan-protocol|LAN Client/Server Protocol]].

---

## 4. Linux Runtime Environment Fixes (`apps/common_linux_env.py`)
To prevent Qt QML font crashes, GVFS/GIO symbol mismatches, and GLX/OpenGL failures on older Intel iGPUs (detailed in root `ubuntu-linuxmint-qt-problem.md`):
- Defaults `LIBGL_ALWAYS_SOFTWARE="1"` and `QT_QUICK_BACKEND="software"` on Linux when not overridden.
- Configures `QQuickWindow.setGraphicsApi(QSGRendererInterface.GraphicsApi.Software)`.
- Clears `GIO_MODULE_DIR` in frozen bundles to avoid GLib/GIO symbol collisions with host GVFS modules.

---

## 5. GitHub Actions CI/CD & Branch Strategy (`.github/workflows/`)
- **Test-Only CI (`.github/workflows/ci.yml`, `CI (Test & Build)`)**:
  - Triggers on `push` to `dev`, `pull_request` to `dev`/`main`, and manual `workflow_dispatch` (`contents: read`, no release publishing).
  - `test` (`ubuntu-24.04`) runs headless `QT_QPA_PLATFORM=offscreen pytest -q`, gating `build-windows` (with silent install/uninstall verification of `netsh` firewall rules), `build-linux` (`dpkg -I`/`dpkg -c` verification on `librarianmanagement_*.deb`), and `build-macos` (7-day artifact retention).
- **Main & Tag Release (`.github/workflows/release.yml`)**:
  - Triggers exclusively on `push` to `main`, tags `v*.*.*`, or manual `workflow_dispatch`.
  - Runs headless `pytest` on **Python 3.12** (preventing Shiboken refcount decref issues on `None`), resolves `outputs.version` and `outputs.tag` (`v<VERSION>`) once, builds native installers only, cleans stale tags/releases, and publishes `v<VERSION>` with `RELEASE_NOTES.md` and `SHA256SUMS.txt`.
- **Single-Command Version Bump (`scripts/bump_version.py`)**:
  - Delegates to `core/shared/version.py` (`calculate_next_version`, `get_git_tags`, `is_version_released`, `update_version_files`).
  - Usage: `python scripts/bump_version.py [patch|minor|major|<X.Y.Z>] [--dry-run] [--force]`.
  - Refuses duplicate `v<version>` tags unless `--force` is passed; syncs `VERSION` and `packaging/installers/windows/installer.iss` (`#define AppVersion`).

## Known Caveats / Code Drift
- Earlier wiki revisions incorrectly cited `collect_all('pythainlp')`; the actual spec bundles only `words_th.txt` and `pythainlp.tokenize`.
- `launcher.py` is a source/dev utility only (not packaged as its own installer) and uses Qt Widgets (`QApplication`) with an interactive console fallback if `PySide6` is absent.
- `packaging/installers/windows/installer.iss` retains a fallback `SourceExe` single-file branch alongside `SourceDir` onedir packaging used by CI.

## Related Pages
- [[wiki/architecture/overview|System Architecture & Topology]]
- [[wiki/architecture/lan-protocol|LAN Client/Server Protocol]]
- [[wiki/architecture/logging-and-diagnostics|Logging, Crash Capture & System Diagnostics]]
- [[wiki/architecture/tooling-and-testing|Tooling, Scripts & Testing]]
- [[wiki/apps/common-qml|Common QML Components Library]]
- [[wiki/services/isbn-and-barcode|ISBN & Barcode Label Services]]
