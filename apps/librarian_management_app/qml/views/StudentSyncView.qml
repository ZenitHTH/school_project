import QtQuick 2.15
import QtQuick.Controls 2.15
import QtQuick.Layouts 1.15
import QtQuick.Dialogs
import "../../../common_qml"
import "../../../common_qml/Theme.js" as Theme
import "../../../common_qml/Typography.js" as Typography

Rectangle {
    id: root
    color: Theme.surfaceWhite

    property alias snapshotPathInput: snapshotPathInput
    property alias btnBrowseSyncFile: btnBrowseSyncFile
    property alias syncFileDialog: syncFileDialog
    property alias missingPolicyCombo: missingPolicyCombo
    property alias btnPreviewDiff: btnPreviewDiff
    property alias applySyncBtn: applySyncBtn
    property alias diffSummaryText: diffSummaryText
    property alias diffDetailsList: diffDetailsList
    property alias diffModel: diffModel
    property alias syncStatusBanner: syncStatusBanner
    property alias filterAllBtn: filterAllBtn
    property alias filterStatusBtn: filterStatusBtn
    property alias filterUpdatedBtn: filterUpdatedBtn
    property alias filterNewBtn: filterNewBtn
    property alias filterMissingBtn: filterMissingBtn
    property alias btnExportStudentSnapshot: btnExportStudentSnapshot
    property alias exportStudentDialog: exportStudentDialog

    readonly property string selectedMissingPolicy: missingPolicyCombo.currentValue || "mark_transferred_out"
    readonly property real uiScale: (typeof window !== "undefined" && window && window.fontScale) ? window.fontScale : 1.0

    property var allDiffItems: []
    property string activeFilter: "all"
    property int countAll: 0
    property int countStatus: 0
    property int countUpdated: 0
    property int countNew: 0
    property int countMissing: 0
    property bool _initialized: false

    signal previewDiffRequested()
    signal applySyncRequested()
    signal exportStudentSnapshotRequested(string path)

    Component.onCompleted: _initialized = true

    function clearPreview() {
        allDiffItems = []
        activeFilter = "all"
        countAll = 0
        countStatus = 0
        countUpdated = 0
        countNew = 0
        countMissing = 0
        diffModel.clear()
        applySyncBtn.enabled = false
        diffSummaryText.text = "กด 'ตรวจสอบความเปลี่ยนแปลง' เพื่อดูรายการก่อนนำเข้า"
        syncStatusBanner.isError = false
        syncStatusBanner.text = ""
    }

    function setDiffFilter(filterKey) {
        activeFilter = filterKey || "all"
        diffModel.clear()
        for (var i = 0; i < allDiffItems.length; i++) {
            var item = allDiffItems[i]
            if (activeFilter === "all"
                || (activeFilter === "status" && item.cat_status)
                || (activeFilter === "updated" && item.cat_updated)
                || (activeFilter === "new" && item.cat_new)
                || (activeFilter === "missing" && item.cat_missing)) {
                diffModel.append(item)
            }
        }
    }

    function _formatFieldChanges(changesObj) {
        if (!changesObj) return ""
        var labels = { full_name: "ชื่อ", status: "สถานะ", grade_level: "ชั้น", room: "ห้อง" }
        var parts = []
        var keys = Object.keys(changesObj)
        for (var i = 0; i < keys.length; i++) {
            var k = keys[i]
            var c = changesObj[k]
            var lbl = labels[k] || k
            parts.push(lbl + ": " + (c.old !== undefined ? c.old : "-") + " -> " + (c.new !== undefined ? c.new : "-"))
        }
        return parts.join(", ")
    }

    function setPreviewResult(res) {
        diffModel.clear()
        allDiffItems = []
        if (!res || !res.ok) {
            var errMsg = (res && res.error) ? res.error : "ตรวจสอบไฟล์ไม่สำเร็จ"
            diffSummaryText.text = "เกิดข้อผิดพลาด: " + errMsg
            applySyncBtn.enabled = false
            syncStatusBanner.isError = true
            syncStatusBanner.text = "✗ " + errMsg
            return
        }

        var d = res.data || {}
        var s = d.summary || {}
        var termPart = ""
        if (d.detected_year && Number(d.detected_year) > 0) {
            var yr = Number(d.detected_year)
            var beYear = yr < 2400 ? yr + 543 : yr
            termPart = " (ปี " + beYear + (d.detected_semester ? (" ภาค " + d.detected_semester) : "") + ")"
        }
        diffSummaryText.text = "ผลการตรวจสอบ" + termPart + ": นักเรียนใหม่ " + (s.new_count || 0)
            + " คน, ย้ายห้อง/อัปเดต " + (s.updated_count || 0)
            + " คน, เปลี่ยนสถานะ " + (s.status_changes_count || 0)
            + " คน, เปลี่ยนรหัส ID " + (s.id_renumbered_count || 0)
            + " คน, ไม่มีในไฟล์ " + (s.missing_count || 0) + " คน"

        var items = []
        var changed = d.changed || []
        for (var i = 0; i < changed.length; i++) {
            var c = changed[i]
            var hasOther = false
            if (c.changes) {
                var ck = Object.keys(c.changes)
                for (var k = 0; k < ck.length; k++) {
                    if (ck[k] !== "status") {
                        hasOther = true
                        break
                    }
                }
            }
            var changeTxt = _formatFieldChanges(c.changes)
            items.push({
                desc: "• " + (c.status_changed ? "[เปลี่ยนสถานะ] " : "[ย้ายห้อง/อัปเดต] ")
                    + c.student_name + " (รหัส " + c.student_id + ")"
                    + (changeTxt ? (" — " + changeTxt) : ""),
                is_status: Boolean(c.status_changed),
                cat_status: Boolean(c.status_changed),
                cat_updated: hasOther,
                cat_new: false,
                cat_missing: false
            })
        }

        var renum = d.id_renumbered || []
        for (var j = 0; j < renum.length; j++) {
            var r = renum[j]
            items.push({
                desc: "• [เปลี่ยนรหัสนักเรียน] " + r.old_id + " -> " + r.new_id + " (" + r.student_name + ")",
                is_status: true,
                cat_status: false,
                cat_updated: true,
                cat_new: false,
                cat_missing: false
            })
        }

        var news = d["new"] || []
        for (var n = 0; n < news.length; n++) {
            var ns = news[n]
            var roomInfo = ns.grade_level ? (" — " + ns.grade_level + (ns.room ? ("/" + ns.room) : "")) : ""
            items.push({
                desc: "• [นักเรียนใหม่] " + ns.full_name + " (รหัส " + ns.student_id + ")" + roomInfo,
                is_status: false,
                cat_status: false,
                cat_updated: false,
                cat_new: true,
                cat_missing: false
            })
        }

        var missing = d.missing || []
        for (var m = 0; m < missing.length; m++) {
            var ms = missing[m]
            items.push({
                desc: "• [ไม่มีในไฟล์] " + ms.full_name + " (รหัส " + ms.student_id + "): "
                    + ms.status + " -> " + ms.target_status,
                is_status: ms.target_status !== ms.status,
                cat_status: false,
                cat_updated: false,
                cat_new: false,
                cat_missing: true
            })
        }

        allDiffItems = items
        countAll = items.length
        countStatus = items.filter(function(x) { return x.cat_status }).length
        countUpdated = items.filter(function(x) { return x.cat_updated }).length
        countNew = items.filter(function(x) { return x.cat_new }).length
        countMissing = items.filter(function(x) { return x.cat_missing }).length
        setDiffFilter("all")

        var warnings = (res.warnings && res.warnings.length > 0) ? res.warnings : (d.warnings || [])
        if (d.can_apply === false) {
            applySyncBtn.enabled = false
            syncStatusBanner.isError = true
            syncStatusBanner.text = "✗ " + (d.blocked_reason || "ไม่สามารถนำเข้าข้อมูลได้ในขณะนี้")
        } else {
            applySyncBtn.enabled = true
            syncStatusBanner.isError = false
            syncStatusBanner.text = warnings.length > 0
                ? ("⚠️ คำเตือนไฟล์ต้นฉบับ (" + warnings.length + "): " + warnings.join(" | "))
                : ""
        }
    }

    function setApplyResult(res) {
        applySyncBtn.enabled = false
        if (res && res.ok) {
            var d = res.data || {}
            var backupPath = d.backup_path || ""
            var warnings = (res.warnings && res.warnings.length > 0) ? res.warnings : (d.warnings || [])
            diffSummaryText.text = "✓ นำเข้าข้อมูลนักเรียนสำเร็จเรียบร้อย!"
            var bannerMsg = "✓ สำรองข้อมูลและนำเข้าข้อมูลนักเรียนสำเร็จเรียบร้อย"
            if (backupPath) {
                bannerMsg += " | ไฟล์สำรอง: " + backupPath
            }
            if (warnings.length > 0) {
                bannerMsg += " | ⚠️ คำเตือน: " + warnings.join(" | ")
            }
            syncStatusBanner.isError = false
            syncStatusBanner.text = bannerMsg
        } else {
            var errMsg = (res && res.error) ? res.error : "นำเข้าข้อมูลไม่สำเร็จ"
            diffSummaryText.text = "เกิดข้อผิดพลาด: " + errMsg
            syncStatusBanner.isError = true
            syncStatusBanner.text = "✗ " + errMsg
        }
    }

    function setExportStudentResult(res) {
        if (res && res.ok) {
            var d = res.data || {}
            var outPath = d.output_path || ""
            var cnt = d.student_count !== undefined ? (" (" + d.student_count + " คน)") : ""
            syncStatusBanner.isError = false
            syncStatusBanner.text = "✓ ส่งออกฐานข้อมูลนักเรียนสำเร็จ" + cnt + (outPath ? (": " + outPath) : "")
        } else {
            syncStatusBanner.isError = true
            syncStatusBanner.text = "✗ " + ((res && res.error) ? res.error : "ส่งออกฐานข้อมูลนักเรียนไม่สำเร็จ")
        }
    }

    FileDialog {
        id: exportStudentDialog
        objectName: "exportStudentDialog"
        title: "บันทึกไฟล์ส่งออกข้อมูลนักเรียน (.sqlite)"
        fileMode: FileDialog.SaveFile
        defaultSuffix: "sqlite"
        nameFilters: ["SQLite Snapshot (*.sqlite *.db)", "All files (*)"]
        onAccepted: root.exportStudentSnapshotRequested(selectedFile.toString())
    }

    FileDialog {
        id: syncFileDialog
        objectName: "syncFileDialog"
        title: "เลือกไฟล์รายชื่อนักเรียน (.xlsx หรือ .sqlite)"
        fileMode: FileDialog.OpenFile
        nameFilters: [
            "Student Data (*.xlsx *.sqlite *.db)",
            "Excel Workbook (*.xlsx)",
            "SQLite Snapshot (*.sqlite *.db)",
            "All files (*)"
        ]
        onAccepted: {
            snapshotPathInput.text = selectedFile.toString()
        }
    }

    ColumnLayout {
        anchors.fill: parent
        anchors.margins: 24
        spacing: 14

        Text {
            text: "ส่งออก / นำเข้า / Sync ข้อมูลนักเรียน (Excel / Snapshot)"
            font.bold: true
            font.pixelSize: 22
            color: Theme.textStrong
            Layout.fillWidth: true
            wrapMode: Text.Wrap
        }

        Text {
            text: "อัปเดตหรือส่งออกข้อมูลนักเรียนในห้องสมุด (.xlsx / .sqlite) พร้อมสำรองฐานข้อมูลอัตโนมัติ (เก็บ 10 ไฟล์ล่าสุด)"
            font.pixelSize: 13
            color: Theme.textMuted
            Layout.fillWidth: true
            wrapMode: Text.Wrap
        }

        Rectangle {
            Layout.fillWidth: true
            implicitHeight: Math.max(88, Math.round(controlsCol.implicitHeight + 28))
            height: implicitHeight
            color: Theme.surfaceSubtle
            border.color: Theme.borderSubtle
            radius: 8

            ColumnLayout {
                id: controlsCol
                anchors.fill: parent
                anchors.margins: 14
                spacing: 10

                RowLayout {
                    Layout.fillWidth: true
                    spacing: 10

                    StyledButton {
                        id: btnBrowseSyncFile
                        objectName: "btnBrowseSyncFile"
                        variant: StyledButton.Neutral
                        text: "📁 เลือกไฟล์ (.xlsx / .sqlite)..."
                        onClicked: syncFileDialog.open()
                    }

                    StyledTextInput {
                        id: snapshotPathInput
                        objectName: "snapshotPathInput"
                        text: "snapshot.sqlite"
                        placeholderText: "path ของไฟล์ .xlsx หรือ snapshot.sqlite"
                        Layout.fillWidth: true
                        Layout.minimumWidth: 200
                        selectByMouse: true
                        onTextChanged: root.clearPreview()
                        onAccepted: root.previewDiffRequested()
                    }
                }

                Flow {
                    Layout.fillWidth: true
                    spacing: 10

                    Text {
                        text: "เมื่อไม่พบชื่อในไฟล์ใหม่:"
                        font.pixelSize: 13
                        color: Theme.textSecondary
                        verticalAlignment: Text.AlignVCenter
                        horizontalAlignment: Text.AlignLeft
                    }

                    StyledComboBox {
                        id: missingPolicyCombo
                        objectName: "missingPolicyCombo"
                        width: Math.max(220, Math.min(280, controlsCol.width))
                        textRole: "label"
                        valueRole: "value"
                        model: [
                            { label: "ย้ายออกอัตโนมัติ (แนะนำ)", value: "mark_transferred_out" },
                            { label: "คงสถานะเดิม", value: "keep" }
                        ]
                        onCurrentIndexChanged: {
                            if (root._initialized) {
                                root.clearPreview()
                            }
                        }
                    }

                    StyledButton {
                        id: btnPreviewDiff
                        objectName: "btnPreviewDiff"
                        variant: StyledButton.Primary
                        text: "🔍 ตรวจสอบความเปลี่ยนแปลง (Preview Diff)"
                        onClicked: root.previewDiffRequested()
                    }

                    StyledButton {
                        id: applySyncBtn
                        objectName: "applySyncBtn"
                        variant: StyledButton.Primary
                        text: "ยืนยันนำเข้าข้อมูล (Apply Sync)"
                        enabled: false
                        onClicked: root.applySyncRequested()
                    }

                    StyledButton {
                        id: btnExportStudentSnapshot
                        objectName: "btnExportStudentSnapshot"
                        variant: StyledButton.Neutral
                        text: "📤 ส่งออก Snapshot (.sqlite)"
                        onClicked: exportStudentDialog.open()
                    }
                }
            }
        }

        ActionFeedbackBanner {
            id: syncStatusBanner
            objectName: "syncStatusBanner"
        }

        // Diff Preview card
        Rectangle {
            Layout.fillWidth: true
            Layout.fillHeight: true
            color: Theme.surfaceSubtle
            border.color: Theme.borderSubtle
            radius: 6
            clip: true

            ColumnLayout {
                anchors.fill: parent
                anchors.margins: 16
                spacing: 10

                Text {
                    id: diffSummaryText
                    objectName: "diffSummaryText"
                    text: "กด 'ตรวจสอบความเปลี่ยนแปลง' เพื่อดูรายการก่อนนำเข้า"
                    font.bold: true
                    font.pixelSize: 15
                    color: Theme.textStrong
                    Layout.fillWidth: true
                    wrapMode: Text.Wrap
                }

                Flow {
                    Layout.fillWidth: true
                    spacing: 8

                    StyledButton {
                        id: filterAllBtn
                        objectName: "filterAllBtn"
                        variant: root.activeFilter === "all" ? StyledButton.Primary : StyledButton.Neutral
                        text: "ทั้งหมด" + (root.countAll > 0 ? " (" + root.countAll + ")" : "")
                        onClicked: root.setDiffFilter("all")
                    }
                    StyledButton {
                        id: filterStatusBtn
                        objectName: "filterStatusBtn"
                        variant: root.activeFilter === "status" ? StyledButton.Primary : StyledButton.Neutral
                        text: "เปลี่ยนสถานะ" + (root.countStatus > 0 ? " (" + root.countStatus + ")" : "")
                        onClicked: root.setDiffFilter("status")
                    }
                    StyledButton {
                        id: filterUpdatedBtn
                        objectName: "filterUpdatedBtn"
                        variant: root.activeFilter === "updated" ? StyledButton.Primary : StyledButton.Neutral
                        text: "ย้ายห้อง-อัปเดต" + (root.countUpdated > 0 ? " (" + root.countUpdated + ")" : "")
                        onClicked: root.setDiffFilter("updated")
                    }
                    StyledButton {
                        id: filterNewBtn
                        objectName: "filterNewBtn"
                        variant: root.activeFilter === "new" ? StyledButton.Primary : StyledButton.Neutral
                        text: "นักเรียนใหม่" + (root.countNew > 0 ? " (" + root.countNew + ")" : "")
                        onClicked: root.setDiffFilter("new")
                    }
                    StyledButton {
                        id: filterMissingBtn
                        objectName: "filterMissingBtn"
                        variant: root.activeFilter === "missing" ? StyledButton.Primary : StyledButton.Neutral
                        text: "ไม่มีในไฟล์" + (root.countMissing > 0 ? " (" + root.countMissing + ")" : "")
                        onClicked: root.setDiffFilter("missing")
                    }
                }

                ListView {
                    id: diffDetailsList
                    objectName: "diffDetailsList"
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    clip: true
                    spacing: 4
                    model: ListModel { id: diffModel; objectName: "diffModel" }
                    delegate: Rectangle {
                        width: diffDetailsList.width
                        implicitHeight: Math.max(36, Math.round(diffRowText.implicitHeight + 12))
                        height: implicitHeight
                        color: index % 2 === 0 ? Theme.surfaceWhite : Theme.surfaceSubtle
                        radius: 4
                        Component.onCompleted: Typography.applyToItem(this)

                        Text {
                            id: diffRowText
                            anchors.fill: parent
                            anchors.margins: 6
                            text: model.desc
                            color: model.is_status ? Theme.errorDeep : Theme.textStrong
                            font.bold: model.is_status
                            font.pixelSize: Math.max(11, Math.round(13 * root.uiScale))
                            wrapMode: Text.Wrap
                            horizontalAlignment: Text.AlignLeft
                            verticalAlignment: Text.AlignVCenter
                        }
                    }
                }
            }
        }
    }
}
