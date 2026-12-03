import QtQuick 2.15
import QtQuick.Controls 2.15
import QtQuick.Layouts 1.15
import "Theme.js" as Theme
import "Typography.js" as Typography

Item {
    id: panelRoot

    property string logDirPath: ""
    property string appLogPath: ""
    property string crashExcerpt: ""
    property string statusMessage: ""
    property bool statusIsError: false
    property bool _ready: false

    property alias systemLogList: systemLogList
    property alias systemLogModel: systemLogModel
    property alias chkErrorsOnly: chkErrorsOnly

    Component.onCompleted: _ready = true

    function getActiveAdapter() {
        if (typeof librarianAdmin !== "undefined" && librarianAdmin) return librarianAdmin
        if (typeof studentAdmin !== "undefined" && studentAdmin) return studentAdmin
        if (typeof boothAdapter !== "undefined" && boothAdapter) return boothAdapter
        return null
    }

    function _parsePayload(raw) {
        return typeof raw === "string" ? JSON.parse(raw) : raw
    }

    function refresh() {
        var adapter = getActiveAdapter()
        if (!adapter || !adapter.getSystemLogs) return
        try {
            var res = _parsePayload(adapter.getSystemLogs(250, chkErrorsOnly.checked))
            if (!res || !res.ok) {
                statusIsError = true
                statusMessage = (res && res.error) ? String(res.error) : "ไม่สามารถโหลดบันทึกข้อผิดพลาดระบบได้"
                return
            }
            var data = res.data || {}
            logDirPath = data.log_dir || ""
            appLogPath = data.app_log_path || ""
            crashExcerpt = String(data.crash_excerpt || "").trim()
            systemLogModel.clear()
            var entries = data.entries || []
            for (var i = 0; i < entries.length; i++) {
                var e = entries[i] || {}
                systemLogModel.append({
                    timestamp: String(e.timestamp || ""),
                    level: String(e.level || "INFO").toUpperCase(),
                    logger: String(e.logger || ""),
                    message: String(e.message || ""),
                    raw: String(e.raw || "")
                })
            }
            statusIsError = false
            statusMessage = ""
        } catch (err) {
            statusIsError = true
            statusMessage = "ไม่สามารถอ่านข้อมูล Log ได้: " + String(err)
        }
    }

    function openFolder() {
        var adapter = getActiveAdapter()
        if (!adapter || !adapter.openLogFolder) return
        try {
            var res = _parsePayload(adapter.openLogFolder())
            statusIsError = !(res && res.ok)
            statusMessage = (res && res.ok)
                ? ("เปิดโฟลเดอร์ Log แล้ว" + (res.path ? (": " + res.path) : ""))
                : ((res && res.error) ? String(res.error) : "ไม่สามารถเปิดโฟลเดอร์ Log ได้")
        } catch (err) {
            statusIsError = true
            statusMessage = "ไม่สามารถเปิดโฟลเดอร์ Log ได้: " + String(err)
        }
    }

    ColumnLayout {
        anchors.fill: parent
        spacing: 10

        Text {
            objectName: "systemLogPathText"
            Layout.fillWidth: true
            text: panelRoot.appLogPath ? ("ไฟล์ Log: " + panelRoot.appLogPath)
                : (panelRoot.logDirPath ? ("โฟลเดอร์ Log: " + panelRoot.logDirPath) : "บันทึกข้อผิดพลาดระบบและ Crash Diagnostics")
            color: Theme.textMuted; font.pixelSize: 12; wrapMode: Text.WrapAnywhere
        }

        Flow {
            Layout.fillWidth: true
            spacing: 10

            CheckBox {
                id: chkErrorsOnly
                objectName: "chkErrorsOnly"
                checked: false
                text: "แสดงเฉพาะ Error / Crash"
                implicitWidth: Math.min(parent.width, Math.round(chkLabel.implicitWidth + (indicator ? indicator.width : 20) + spacing + 10))
                implicitHeight: Math.max(38, Math.round(chkLabel.implicitHeight + 12))
                height: implicitHeight
                contentItem: Text {
                    id: chkLabel; text: chkErrorsOnly.text; font: chkErrorsOnly.font; color: Theme.textPrimary
                    verticalAlignment: Text.AlignVCenter
                    leftPadding: (chkErrorsOnly.indicator ? chkErrorsOnly.indicator.width : 20) + chkErrorsOnly.spacing
                }
                onCheckedChanged: if (panelRoot._ready && panelRoot.visible) panelRoot.refresh()
            }

            StyledButton { id: btnRefreshSystemLogs; objectName: "btnRefreshSystemLogs"; text: "รีเฟรช"; variant: StyledButton.Neutral; onClicked: panelRoot.refresh() }
            StyledButton { id: btnOpenLogFolder; objectName: "btnOpenLogFolder"; text: "เปิดโฟลเดอร์ Log"; variant: StyledButton.Primary; onClicked: panelRoot.openFolder() }
        }

        ActionFeedbackBanner { objectName: "systemLogFeedbackBanner"; text: panelRoot.statusMessage; isError: panelRoot.statusIsError; duration: 5000 }

        Rectangle {
            objectName: "crashAlertBanner"
            visible: panelRoot.crashExcerpt !== ""
            Layout.fillWidth: true
            color: Theme.errorBackground; border.color: Theme.errorBorder; border.width: 1; radius: 8
            implicitHeight: visible ? Math.round(crashCol.implicitHeight + 20) : 0; height: implicitHeight; clip: true
            ColumnLayout {
                id: crashCol
                anchors.left: parent.left; anchors.right: parent.right; anchors.top: parent.top; anchors.margins: 10; spacing: 6
                Text { text: "⚠️ พบรายงานข้อผิดพลาดร้ายแรงล่าสุด (crash.log)"; font.bold: true; font.pixelSize: 13; color: Theme.errorText; wrapMode: Text.Wrap; Layout.fillWidth: true }
                Text { objectName: "crashExcerptText"; text: panelRoot.crashExcerpt; font.family: "monospace"; font.pixelSize: 11; color: Theme.errorText; wrapMode: Text.WrapAnywhere; maximumLineCount: 8; elide: Text.ElideRight; Layout.fillWidth: true }
            }
        }

        ListView {
            id: systemLogList
            objectName: "systemLogList"
            Layout.fillWidth: true; Layout.fillHeight: true; clip: true
            model: ListModel { id: systemLogModel; objectName: "systemLogModel" }

            Rectangle {
                anchors.fill: parent; visible: systemLogModel.count === 0; color: "transparent"
                Text { anchors.centerIn: parent; width: Math.max(0, parent.width - 32); horizontalAlignment: Text.AlignHCenter; wrapMode: Text.Wrap; text: "ไม่พบบันทึกข้อผิดพลาดระบบ"; color: Theme.textFaint; font.pixelSize: 14 }
            }

            delegate: Rectangle {
                id: sysRow
                width: (typeof systemLogList !== "undefined" && systemLogList) ? systemLogList.width : 600
                readonly property real uiScale: (typeof window !== "undefined" && window && window.fontScale) ? window.fontScale : (Typography.scale(12) / 12.0)
                readonly property string lvl: (typeof model !== "undefined" && model && model.level) ? String(model.level).toUpperCase() : "INFO"
                readonly property bool isErrorLvl: lvl === "ERROR" || lvl === "CRITICAL"
                readonly property bool isWarnLvl: lvl === "WARNING" || lvl === "WARN"
                implicitHeight: Math.max(48, Math.round(sysRowContent.implicitHeight + 20)); height: implicitHeight
                border.color: Theme.borderSubtle; color: index % 2 === 0 ? Theme.surfaceWhite : Theme.surfaceSubtle
                Component.onCompleted: Typography.applyToItem(this)

                RowLayout {
                    id: sysRowContent
                    anchors.left: parent.left; anchors.right: parent.right; anchors.top: parent.top; anchors.margins: 10; spacing: 10
                    Rectangle {
                        objectName: "severityBadge"
                        radius: 4; border.width: 1
                        color: sysRow.isErrorLvl ? Theme.errorBackground : (sysRow.isWarnLvl ? "#fef3c7" : Theme.surfaceHover)
                        border.color: sysRow.isErrorLvl ? Theme.errorBorder : (sysRow.isWarnLvl ? "#fde68a" : Theme.borderDefault)
                        implicitWidth: Math.max(Math.round(74 * sysRow.uiScale), Math.round(badgeText.implicitWidth + 16))
                        implicitHeight: Math.max(24, Math.round(badgeText.implicitHeight + 8)); height: implicitHeight
                        Layout.alignment: Qt.AlignTop
                        Text { id: badgeText; anchors.centerIn: parent; text: sysRow.lvl; font.bold: true; font.pixelSize: Math.max(9, Math.round(11 * sysRow.uiScale)); color: sysRow.isErrorLvl ? Theme.errorText : (sysRow.isWarnLvl ? "#92400e" : Theme.textSecondary) }
                    }
                    ColumnLayout {
                        Layout.fillWidth: true; spacing: 3
                        RowLayout {
                            Layout.fillWidth: true; spacing: 8
                            Text { text: (typeof model !== "undefined" && model && model.timestamp) ? model.timestamp : ""; color: Theme.textMuted; font.pixelSize: Math.max(10, Math.round(11 * sysRow.uiScale)) }
                            Text { text: (typeof model !== "undefined" && model && model.logger) ? ("[" + model.logger + "]") : ""; visible: text !== ""; color: Theme.accentDeep; font.bold: true; font.pixelSize: Math.max(10, Math.round(11 * sysRow.uiScale)); elide: Text.ElideRight; Layout.fillWidth: true }
                        }
                        Text { text: (typeof model !== "undefined" && model) ? (model.message || model.raw || "") : ""; color: sysRow.isErrorLvl ? Theme.errorText : Theme.textPrimary; font.pixelSize: Math.max(10, Math.round(13 * sysRow.uiScale)); wrapMode: Text.WrapAnywhere; Layout.fillWidth: true }
                    }
                }
            }
        }
    }
}
