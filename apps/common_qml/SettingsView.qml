import QtQuick 2.15
import "Theme.js" as Theme
import QtQuick.Controls 2.15
import QtQuick.Layouts 1.15
import QtQuick.Window 2.15
import "Typography.js" as Typography

Rectangle {
    id: settingsRoot
    objectName: "settingsRoot"
    color: Theme.surfaceSubtle

    property string currentFontFamily: "System Default"
    property string activeFontFamily: ""
    property int currentFontSize: 14
    property real currentUiScale: 1.0
    property var targetWindow: null
    property bool showLanServerCard: false
    property bool showLanClientCard: false
    property bool showBookTransferCard: false
    property bool _loadingSettings: false
    property bool hasLogDiagnostics: false
    property string diagnosticsLogDir: ""
    property string diagnosticsStatus: ""
    property bool diagnosticsStatusError: false

    signal settingsChanged()
    signal resetRequested()
    signal lanConnectionUpdated(var status)
    signal bookTransferExportRequested(string path, string fmt)
    signal bookTransferPreviewRequested(string path, string mode)
    signal bookTransferImportRequested(string path, string mode)

    property alias fontFamilyCombo: controlsCard.fontFamilyCombo
    property alias fontSizeSlider: controlsCard.fontSizeSlider
    property alias btnFontSizeMinus: controlsCard.btnFontSizeMinus
    property alias btnFontSizePlus: controlsCard.btnFontSizePlus
    property alias scaleSlider: controlsCard.scaleSlider
    property alias btnResetSettings: footerBar.btnResetSettings
    property alias btnSaveSettings: footerBar.btnSaveSettings
    property alias previewCard: previewCard
    property alias lanServerCard: lanServerCard
    property alias lanClientCard: lanClientCard
    property alias bookTransferCard: bookTransferCard

    function refreshLanServerInfo() { if (showLanServerCard) lanServerCard.refreshFromAdapter() }
    function refreshLanClientInfo() { if (showLanClientCard) lanClientCard.refreshFromAdapter() }

    Timer { id: statusTimer; interval: 4000; repeat: false; onTriggered: footerBar.saveStatusText.text = "" }
    Timer { id: sliderDebounceTimer; interval: 60; repeat: false; onTriggered: settingsRoot.applySettingsToWindow() }

    function getActiveAdapter() {
        if (typeof librarianAdmin !== "undefined" && librarianAdmin) return librarianAdmin
        if (typeof studentAdmin !== "undefined" && studentAdmin) return studentAdmin
        if (typeof boothAdapter !== "undefined" && boothAdapter) return boothAdapter
        return null
    }

    function _applySettingsPayload(data) {
        if (!data) return
        if (data.font_size) {
            currentFontSize = data.font_size
            fontSizeSlider.value = data.font_size
        }
        if (data.ui_scale) {
            currentUiScale = data.ui_scale
            scaleSlider.value = Math.round(data.ui_scale * 100)
        }
        if (data.font_family) {
            currentFontFamily = data.font_family
            activeFontFamily = (data.font_family === "System Default") ? "" : data.font_family
            var idx = fontFamilyCombo.model.indexOf(data.font_family)
            if (idx >= 0) {
                fontFamilyCombo.currentIndex = idx
            }
        }
    }

    function loadPersistedSettings() {
        var adapter = getActiveAdapter()
        if (!adapter || !adapter.loadSettings) return
        _loadingSettings = true
        try {
            var raw = adapter.loadSettings()
            var res = JSON.parse(raw)
            _applySettingsPayload(res.data || res)
        } catch (e) {
            console.warn("Failed to load persisted settings:", e)
        } finally {
            _loadingSettings = false
        }
        applySettingsToWindow()
    }

    function saveSettings() {
        var adapter = getActiveAdapter()
        if (!adapter || !adapter.saveSettings) {
            footerBar.saveStatusText.text = "✓ บันทึกการตั้งค่าเรียบร้อยแล้ว"
            statusTimer.restart()
            return
        }
        try {
            var res = JSON.parse(adapter.saveSettings(currentFontFamily, currentFontSize, currentUiScale))
            footerBar.saveStatusText.text = res.ok ? "✓ บันทึกการตั้งค่าเรียบร้อยแล้ว" : ("✗ " + (res.error || "บันทึกไม่สำเร็จ"))
        } catch (e) {
            console.warn("Failed to save settings:", e)
            footerBar.saveStatusText.text = "✗ บันทึกไม่สำเร็จ"
        }
        statusTimer.restart()
    }

    function resetToDefaults() {
        var adapter = getActiveAdapter()
        if (adapter && adapter.resetSettings) {
            try {
                adapter.resetSettings()
            } catch (e) {
                console.warn("Failed to reset settings via adapter:", e)
            }
        }
        _loadingSettings = true
        fontFamilyCombo.currentIndex = 0
        fontSizeSlider.value = 14
        scaleSlider.value = 100
        currentFontFamily = "System Default"
        activeFontFamily = ""
        currentFontSize = 14
        currentUiScale = 1.0
        _loadingSettings = false
        footerBar.saveStatusText.text = ""
        resetRequested()
        settingsChanged()
    }

    function applySettingsToWindow() {
        var win = targetWindow || Window.window || settingsRoot
        var factor = (currentFontSize / 14.0) * currentUiScale
        Typography.applyToTree(win, { family: activeFontFamily, factor: factor }, previewCard)
        var px = Math.round(currentFontSize * currentUiScale)
        var adapter = getActiveAdapter()
        if (adapter && adapter.setAppFont) adapter.setAppFont(activeFontFamily, px)
    }

    Component.onCompleted: {
        loadPersistedSettings()
        loadLogDiagnostics()
    }

    function loadLogDiagnostics() {
        var adapter = getActiveAdapter()
        hasLogDiagnostics = !!(adapter && adapter.openLogFolder)
        if (!adapter || !adapter.getLogInfo) return
        try {
            var raw = adapter.getLogInfo()
            var res = typeof raw === "string" ? JSON.parse(raw) : raw
            if (res && res.ok && res.data) {
                diagnosticsLogDir = res.data.log_dir || res.data.app_log || ""
            }
        } catch (e) {
            console.warn("Failed to load log info:", e)
        }
    }

    function openSettingsLogFolder() {
        var adapter = getActiveAdapter()
        if (!adapter || !adapter.openLogFolder) return
        try {
            var raw = adapter.openLogFolder()
            var res = typeof raw === "string" ? JSON.parse(raw) : raw
            if (res && res.ok) {
                diagnosticsStatusError = false
                diagnosticsStatus = "✓ เปิดโฟลเดอร์ Log แล้ว" + (res.path ? (": " + res.path) : "")
            } else {
                diagnosticsStatusError = true
                diagnosticsStatus = "✗ " + ((res && res.error) ? res.error : "ไม่สามารถเปิดโฟลเดอร์ Log ได้")
            }
        } catch (e) {
            diagnosticsStatusError = true
            diagnosticsStatus = "✗ ไม่สามารถเปิดโฟลเดอร์ Log ได้"
        }
    }
    onSettingsChanged: {
        if (_loadingSettings) return
        if (controlsCard.fontSizeSlider.pressed || controlsCard.scaleSlider.pressed) {
            sliderDebounceTimer.restart()
        } else {
            sliderDebounceTimer.stop()
            applySettingsToWindow()
        }
        if (footerBar.saveStatusText.text !== "") {
            footerBar.saveStatusText.text = ""
        }
    }
    onTargetWindowChanged: applySettingsToWindow()

    Connections {
        target: controlsCard.fontSizeSlider
        function onPressedChanged() {
            if (!controlsCard.fontSizeSlider.pressed && sliderDebounceTimer.running) {
                sliderDebounceTimer.stop()
                settingsRoot.applySettingsToWindow()
            }
        }
    }

    Connections {
        target: controlsCard.scaleSlider
        function onPressedChanged() {
            if (!controlsCard.scaleSlider.pressed && sliderDebounceTimer.running) {
                sliderDebounceTimer.stop()
                settingsRoot.applySettingsToWindow()
            }
        }
    }

    ScrollView {
        id: scrollPane
        anchors.fill: parent
        anchors.margins: 24
        clip: true

        ColumnLayout {
            width: scrollPane.availableWidth
            spacing: 16

            SettingsHeader {}

            SettingsControlsCard {
                id: controlsCard
                onFontChanged: (family) => {
                    if (settingsRoot._loadingSettings) return
                    settingsRoot.currentFontFamily = family
                    settingsRoot.activeFontFamily = (family === "System Default") ? "" : family
                    settingsRoot.settingsChanged()
                }
                onFontSizeChanged: (size) => {
                    if (settingsRoot._loadingSettings) return
                    settingsRoot.currentFontSize = size
                    settingsRoot.settingsChanged()
                }
                onUiScaleChanged: (scale) => {
                    if (settingsRoot._loadingSettings) return
                    settingsRoot.currentUiScale = scale
                    settingsRoot.settingsChanged()
                }
            }

            SettingsPreviewCard {
                id: previewCard
                objectName: "previewCard"
                currentFontFamily: settingsRoot.currentFontFamily
                activeFontFamily: settingsRoot.activeFontFamily
                currentFontSize: settingsRoot.currentFontSize
                currentUiScale: settingsRoot.currentUiScale
            }

            SettingsFooter {
                id: footerBar
                onResetClicked: settingsRoot.resetToDefaults()
                onSaveClicked: settingsRoot.saveSettings()
            }

            SettingsLanServerCard {
                id: lanServerCard
                objectName: "lanServerCard"
                visible: settingsRoot.showLanServerCard
            }

            SettingsLanClientCard {
                id: lanClientCard
                objectName: "lanClientCard"
                visible: settingsRoot.showLanClientCard
                onConnectionUpdated: (st) => settingsRoot.lanConnectionUpdated(st)
            }

            DatabaseTransferCard {
                id: bookTransferCard
                objectName: "bookTransferCard"
                visible: settingsRoot.showBookTransferCard
                onExportRequested: (path, fmt) => settingsRoot.bookTransferExportRequested(path, fmt)
                onPreviewRequested: (path, mode) => settingsRoot.bookTransferPreviewRequested(path, mode)
                onImportRequested: (path, mode) => settingsRoot.bookTransferImportRequested(path, mode)
            }

            Rectangle {
                id: diagnosticsCard
                objectName: "settingsDiagnosticsCard"
                visible: settingsRoot.hasLogDiagnostics
                Layout.fillWidth: true
                color: Theme.surfaceWhite
                radius: 10
                border.color: Theme.borderSubtle
                implicitHeight: visible ? Math.round(diagLayout.implicitHeight + 28) : 0
                height: implicitHeight
                clip: true

                ColumnLayout {
                    id: diagLayout
                    anchors.left: parent.left
                    anchors.right: parent.right
                    anchors.top: parent.top
                    anchors.margins: 14
                    spacing: 8

                    RowLayout {
                        Layout.fillWidth: true
                        spacing: 12

                        ColumnLayout {
                            Layout.fillWidth: true
                            spacing: 4

                            Text {
                                text: "บันทึกข้อผิดพลาดและไฟล์ Log (Diagnostics)"
                                font.bold: true
                                font.pixelSize: 14
                                color: Theme.textStrong
                                wrapMode: Text.Wrap
                                Layout.fillWidth: true
                            }

                            Text {
                                objectName: "settingsLogPathText"
                                text: settingsRoot.diagnosticsLogDir ? ("โฟลเดอร์ Log: " + settingsRoot.diagnosticsLogDir) : "เปิดโฟลเดอร์ไฟล์บันทึกข้อผิดพลาดของระบบ"
                                font.pixelSize: 12
                                color: Theme.textMuted
                                wrapMode: Text.WrapAnywhere
                                Layout.fillWidth: true
                            }
                        }

                        StyledButton {
                            id: btnSettingsOpenLogFolder
                            objectName: "btnSettingsOpenLogFolder"
                            text: "เปิดโฟลเดอร์ Log"
                            variant: StyledButton.Neutral
                            onClicked: settingsRoot.openSettingsLogFolder()
                        }
                    }

                    Text {
                        objectName: "settingsDiagnosticsStatusText"
                        visible: settingsRoot.diagnosticsStatus !== ""
                        text: settingsRoot.diagnosticsStatus
                        color: settingsRoot.diagnosticsStatusError ? Theme.errorDot : Theme.successDot
                        font.pixelSize: 12
                        font.bold: true
                        wrapMode: Text.WrapAnywhere
                        Layout.fillWidth: true
                    }
                }
            }
        }
    }
}
