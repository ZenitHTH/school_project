---
owners:
  - apps/common_qml/
  - core/shared/settings_service.py
  - core/shared/settings_adapter_mixin.py
tests:
  - tests/test_qml_loads.py
  - tests/test_ui_settings_view.py
  - tests/test_ui_system_logs.py
  - tests/test_ui_db_transfer.py
  - tests/test_ui_text_and_dropdown_alignment.py
  - tests/test_ui_responsive_delegates.py
  - tests/test_placeholder_and_settings_persistence.py
  - tests/test_adversarial_settings_and_placeholders.py
  - tests/test_bundled_fonts.py
last_synced: d995b7f
---

# Common QML Components Library (`apps/common_qml/`)

The `apps/common_qml/` module (`qmldir`, 23 component entries + `Theme.js` + `Typography.js` + `AdapterHelper.js`) provides shared UI components reused across [[wiki/apps/student-management-app|Student Management]], [[wiki/apps/librarian-management-app|Librarian Management]], and [[wiki/apps/booth-app|Self-Service Booth]].

---

## 1. Components Reference

### 1.1 `StyledSearchField.qml`
- Standardized search input with white background, `#cbd5e1` border, blue focus ring, dark text `#0f172a`, and placeholder text.
- Replaces native `TextField` controls that render poorly on Linux desktop themes or system dark modes.
- Sizing invariants: `implicitWidth: Math.max(180, Math.round(contentWidth + leftPadding + rightPadding + 20))`, `implicitHeight: Math.max(38, Math.round(((font.pixelSize > 0 ? font.pixelSize : 14)) * 2.2))`, 12px horizontal padding, `TextInput.AlignVCenter`.
- **Signals**: `onAccepted`.

### 1.2 `StyledTextInput.qml`
- Standardized text input with white background, `#cbd5e1` border, blue focus ring (`#2563eb`), dark text `#0f172a`, and WCAG AA placeholder text `#64748b`.
- Sizing invariants: `implicitWidth >= 120`, `implicitHeight: Math.max(38, Math.round(((font.pixelSize > 0 ? font.pixelSize : 14)) * 2.2))`, `leftPadding: 12`, `rightPadding: 12`, `verticalAlignment: TextInput.AlignVCenter`, and `background.implicitHeight: control.implicitHeight`.
- Enables mouse selection (`selectByMouse: true`, `selectionColor: "#bfdbfe"`, `selectedTextColor: "#0f172a"`).

### 1.3 `StyledButton.qml` & `StyledComboBox.qml`
- **`StyledButton.qml`**: Shared `Button` root with `enum Variant { Primary, Neutral, Danger, Ghost }`, all styled from `Theme.js`. Supports dynamic variants and custom `background`/`contentItem` overrides when needed.
- **`StyledComboBox.qml`**: Shared `ComboBox` enforcing left-aligned, vertically centered text (12px left padding) on both `contentItem` and dropdown `ItemDelegate`.
  - Its overridden `popup` declares its own `contentItem: ListView` (`clip: true`, `model: control.delegateModel`, `ScrollBar.vertical: ScrollBar {}`, popup height capped at `240px`). Without that `ListView`, Qt Quick Controls 2 renders an empty `0px` popup.
  - Its `delegate` declares `required property var model` + `required property int index` with `text: model[control.textRole]`.
  - The delegate's `contentItem` Text binds `text: comboRow.text` (via delegate `id`) rather than bare `text: text`, which would stay blank in QML.
  - Regression-tested by `tests/test_ui_librarian.py::test_category_dropdown_renders_options`.

### 1.4 `StyledDialog.qml`
- Shared **real native movable OS `Window`** (`QtQuick.Window 2.15`, `flags: Qt.Dialog | Qt.WindowTitleHint | Qt.WindowSystemMenuHint | Qt.WindowCloseButtonHint`) replacing the former immovable overlay `QtQuick.Controls.Dialog`.
- Scopes `modality: root.modal ? Qt.WindowModal : Qt.NonModal` to `transientParent`, uses native OS title bar for `title`, keeps the themed OK/Cancel footer (`dialogOkButton` / `dialogCancelButton`, auto-hidden for `Dialog.Close`/`Dialog.NoButton`), and auto-centers over `transientParent` / `Screen` on open with heights bounded to available screen height.
- Preserves full Dialog API parity: `open()`, `close()`, `accept()`, `reject()` (hides + emits `closed()` before `accepted()`/`rejected()`), `opened`, `padding`/`*Padding`, `standardButtons`, `closePolicy`, `Escape` `Shortcut`, `onClosing`, `Component.onDestruction` hide cleanup, and `default property alias contentData: contentArea.data`.
- Because `Window` has no `parent` Item, callers referencing container width must use `transientParent.width` or an explicit `id.width`. Used by all 16 in-app dialog call sites across 7 files (`FirstLaunchDialog`, `LanSettingsDialog`, `BookActionDialogs` ×4, `CategoryActionDialogs` ×3, `EditBookDialog`, `BookCatalogView`, `StudentActionDialogs` ×5).

### 1.5 `PaginationBar.qml`
- Reusable pagination toolbar supporting first, previous, numbered pages, next, last, and summary text (`หน้า X จาก Y (N รายการ)`).
- **Properties**: `currentPage: int`, `totalPages: int`, `totalCount: int`, `countUnit: string`.
- **Signals**: `pageRequested(int page)`.

### 1.6 `ActionFeedbackBanner.qml`
- Notification banner showing success (green) and error (red) feedback states.
- **Properties**: `text`, `isError`, `duration`.

### 1.7 `FirstLaunchDialog.qml`
- `StyledDialog`-based setup wizard shown when an app database is empty and setup has not been completed.
- Offers importing an existing `.xlsx`/`.sqlite` file or initializing a blank standard-schema database.
- **ObjectNames**: `firstLaunchDialog`, `firstLaunchStatusText`, `firstLaunchImportBtn`, `firstLaunchBlankBtn`.

### 1.8 `AuditLogView.qml`
- Tabbed log viewer switching between database activity history (`activeTab: 0`) and in-app system/crash diagnostics (`activeTab: 1`).
- Tab 0 (`tabAuditLogs`): renders `logged_at`, `action`, and `detail` in `logList` / `logModel` with dynamic delegate height and `Typography.applyToItem(this)`.
- Tab 1 (`tabSystemLogs`): embeds `SystemLogPanel` and triggers `systemLogPanel.refresh()` when selected.
- **Properties**: `title`, `logList`, `logModel`, `activeTab`.
- **ObjectNames**: `tabAuditLogs`, `tabSystemLogs`, `logList`, `logModel`, `systemLogPanel`.

### 1.9 `SystemLogPanel.qml`
- Shared diagnostic viewer for inspecting per-app `app.log` entries and `crash.log` excerpts via the active adapter (`librarianAdmin`, `studentAdmin`, or `boothAdapter`), powered by [[wiki/architecture/logging-and-diagnostics|Logging & Diagnostics]].
- Calls `adapter.getSystemLogs(250, chkErrorsOnly.checked)` on refresh and `adapter.openLogFolder()` from `btnOpenLogFolder`.
- Displays path summary (`systemLogPathText`), Error/Crash filter (`chkErrorsOnly`), conditional crash alert banner (`crashAlertBanner` / `crashExcerptText`), severity badges (`severityBadge`), and feedback banner (`systemLogFeedbackBanner`).
- **Functions**: `refresh()`, `openFolder()`.

### 1.10 `SettingsView.qml`
- Runtime visual typography and diagnostics screen, composed from `SettingsHeader.qml`, `SettingsControlsCard.qml`, `SettingsPreviewCard.qml`, and `SettingsFooter.qml`.
- **Settings persistence**: Backed by `SettingsService` (`core/shared/settings_service.py`), which persists JSON (`font_family`, `font_size`, `ui_scale`) to **`~/.school_project/settings.json`** (`DEFAULT_STORAGE_PATH`). Accessed via `SettingsAdapterMixin` slots `loadSettings()`, `saveSettings()`, `resetSettings()`, and `setAppFont()`.
- **Diagnostics card** (`settingsDiagnosticsCard`): Visible when the active adapter exposes `openLogFolder`; calls `getLogInfo()` and `openLogFolder()`.
- **Optional embedded cards**:
  - `showLanServerCard` (default `false`): reveals `SettingsLanServerCard.qml` (`lanServerCard`).
  - `showLanClientCard` (default `false`): reveals `SettingsLanClientCard.qml` (`lanClientCard`; enabled in Booth).
  - `showBookTransferCard` (default `false`): reveals `DatabaseTransferCard.qml` (`bookTransferCard`).
- **Properties**: `currentFontFamily`, `activeFontFamily`, `currentFontSize` (10–24px, default 14), `currentUiScale` (0.5–1.5, default 1.0), `targetWindow`, `hasLogDiagnostics`, `diagnosticsLogDir`, `diagnosticsStatus`, `diagnosticsStatusError`.
- **Signals**: `settingsChanged()`, `resetRequested()`, `lanConnectionUpdated(var status)`, `bookTransferExportRequested(string path, string fmt)`, `bookTransferPreviewRequested(string path, string mode)`, `bookTransferImportRequested(string path, string mode)`.
- **Adapter resolution**: `getActiveAdapter()` checks `librarianAdmin`, then `studentAdmin`, then `boothAdapter`.

### 1.11 `SettingsLanServerCard.qml`
- Embedded card for inspecting and live-configuring the Librarian embedded LAN server ([[wiki/architecture/lan-protocol|LAN Protocol]]).
- Calls `librarianAdmin.getLanConfig()` on load/refresh and `librarianAdmin.saveAndApplyLanConfig(enabled, port, discoveryPort, token)` on save.
- Displays status pill (`lanStatusBadge`), LAN IP, discovery UDP port, endpoint URL, error banner, enable checkbox, port/discovery/token inputs, reset defaults, and apply button.

### 1.12 `SettingsLanClientCard.qml`
- Embedded card in Booth `SettingsView` for inspecting, UDP-discovering, and switching the target Librarian server.
- Calls `boothAdapter.getConnectionStatus()`, `boothAdapter.discoverServer()`, and `boothAdapter.configureConnection(host, port, token)`; emits `connectionUpdated(status)`.

### 1.13 `DatabaseTransferCard.qml`
- Reusable export/preview/import card (`objectName: "databaseTransferCard"`), mounted by `BookTransferSettingsView.qml` in Librarian (and optionally in `SettingsView` when `showBookTransferCard: true`).
- Pure signal-based UI — emits `exportRequested(string path, string fmt)`, `previewRequested(string path, string mode)`, and `importRequested(string path, string mode)` without calling adapters directly.
- Supports formats `sqlite` (`.sqlite`) and `xlsx` (`.xlsx`) via `transferFormatCombo`, and import modes `merge` / `replace` via `transferModeCombo` (changing mode calls `clearPreview()` and disables `btnApplyImportDb` until preview succeeds).
- **Save-dialog `defaultSuffix` handling (`b260b0c`)**:
  - `exportFileDialog` sets `defaultSuffix: root.selectedFormat === "xlsx" ? "xlsx" : "sqlite"` so OS Save dialogs auto-append the extension when omitted by the user.
  - `acceptExportPath(fileUrlOrPath)` performs a JS fallback check (`cleanBase.indexOf(".") < 0`) appending `.xlsx` or `.sqlite` before emitting `exportRequested`.
  - Both `LibrarianAdminAdapter` and `StudentAdminAdapter` mirror this defensively in `_validate_output_path()` by appending `allowed_exts[0]` when no extension is present.
- **Result helpers**: `setPreviewResult(res)` (renders category/book/copy diff counts, respects `can_apply === false` replace blockers), `setExportResult(res)`, `setImportResult(res)`.
- **Key ObjectNames**: `transferFormatCombo`, `btnExportDb`, `transferModeCombo`, `btnPreviewImportDb`, `btnApplyImportDb`, `diffSummaryText`, `statusBanner`.

### 1.14 `Theme.js`
- `.pragma library` single theme-token source (surfaces, borders, text, accent, success, error).
- Shared components reference `Theme.*`; individual app views may still contain local hex literals.

### 1.15 `StatusBadge.qml`, `SurfaceCard.qml`, `LabeledField.qml`, `EmptyStateView.qml`, `AppFileDialog.qml`
- **`StatusBadge.qml`**: Dynamic-height rounded status pill (`text`, `backgroundColor`, `textColor`, `borderColor`, `borderWidth`, `fontSize`, `bold`, `horizontalPadding`, `verticalPadding`, `minHeight`, `minWidth`, `elideMode`, alias `label`). Adopted in `SettingsLanClientCard.qml` and `StudentDetailView.qml` (preserving existing `objectName`s).
- **`SurfaceCard.qml`**: Dynamic-height bordered card container (`padding`, `cardColor`, `cardBorderColor`, `cardBorderWidth`, `contentItem`, default `contentData`) styled from `Theme.js`.
- **`LabeledField.qml`**: Wrapped label + control slot layout (`labelText`, `labelColor`, `labelBold`, `labelFontSize`, alias `label`, default `contentData`). Adopted in `LanSettingsDialog.qml`.
- **`EmptyStateView.qml`**: Centered empty-state card composing `SurfaceCard` (`iconText`, `titleText`, `descriptionText`, `titleFontSize`, `descriptionFontSize`, default `actionsData`).
- **`AppFileDialog.qml`**: `FileDialog` wrapper exposing a unified `defaultSuffix` property. Adopted in `apps/student_management_app/qml/Main.qml` and `apps/librarian_management_app/qml/Main.qml`.

### 1.16 `AdapterHelper.js`
- Shared JS helper providing `getActiveAdapter()` (resolves `librarianAdmin` → `studentAdmin` → `boothAdapter`) and `safeParseJson(raw, fallback, context)` (logs parse errors with `console.warn` instead of silently swallowing).
- Adopted in `SettingsView.qml`, `SystemLogPanel.qml`, and across app QML files to eliminate all 20 former empty `catch (e) {}` blocks.

### 1.17 `Typography.js`
- `.pragma library` tree walker applying `font.family`, scaled `font.pixelSize`, and placeholder defaults dynamically without restart.
- `recordBaseHeight()` skips controls smaller than `24px` to avoid squashing template-sized controls (e.g. plain `CheckBox`, `Slider`) whose initial pre-layout height is transient.
- `extractBaselineSize()` divides out the current scale factor to keep repeated passes idempotent.
- **Functions**: `recordDefaults(obj)`, `applyToNode(obj, config)`, `applyToTree(root, config, skipNode)`, `applyToItem(item)`, `scale(basePx)`.
- **Responsive ListView Delegate Pattern**: Bind delegate text sizes to `(window.fontScale || 1.0)`, compute `implicitHeight: Math.max(minH, Math.round(content.implicitHeight + pad))` with `height: implicitHeight`, and call `Component.onCompleted: Typography.applyToItem(this)`.

### 1.18 Font Assets (`apps/common_qml/fonts/`)
- Bundled fonts shipped in `apps/common_qml/fonts/`: `NotoSansThai-Regular.ttf`, `NotoSansThai-Bold.ttf`, `THSarabunNew.ttf`, `THSarabunNew-Bold.ttf`, `THSarabun.ttf`, `THSarabun-Bold.ttf`, `Tahoma.ttf`, `Tahoma-Bold.ttf`, `SukhumvitSet.ttc`.
- Registered at startup in Python via `core.shared.qt_compat.register_startup_fonts()` (`core/shared/mock_qt.py` kept as a backward-compatible re-export shim). The former unused `BundledFonts.qml` wrapper was removed in Wave 5.

---

## 2. QML Engine Integration
All three `apps/*/main.py` entrypoints add both `common_qml` and its parent directory to the QML import path (using `sys._MEIPASS` in frozen PyInstaller builds):

```python
engine.addImportPath(common_qml_dir)
engine.addImportPath(os.path.dirname(common_qml_dir))
```

In QML: `import "../../common_qml"` (or `"../../../common_qml"` from nested `views/` / `dialogs/`).

---

## Known Caveats / Code Drift
- **`SettingsView.qml` unused optional flags in Librarian**: `SettingsView` still exposes `showLanServerCard` and `showBookTransferCard`, though Librarian sets both to `false` and renders dedicated views (`LanServerSettingsView`, `BookTransferSettingsView`) instead.
- **`SettingsService` global storage path**: `~/.school_project/settings.json` is shared across all three apps on the same OS user account rather than separated per app.
- **`Theme.js` coverage**: App-level views under `apps/*/qml/` still mix local hex colors with `Theme.*` tokens.

## Related Pages
- [[wiki/index|Wiki Index]]
- [[wiki/apps/student-management-app|Student Management App]]
- [[wiki/apps/librarian-management-app|Librarian Management App]]
- [[wiki/apps/booth-app|Self-Service Booth App]]
- [[wiki/architecture/logging-and-diagnostics|Logging & Diagnostics]]
- [[wiki/architecture/lan-protocol|LAN Protocol]]
- [[wiki/architecture/result-type|Result Type & Crash Guards]]
- [[wiki/glossary|Domain Glossary]]
