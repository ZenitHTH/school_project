import QtQuick 2.15
import QtQuick.Controls 2.15
import QtQuick.Layouts 1.15
import "../../../common_qml"
import "../../../common_qml/AdapterHelper.js" as AdapterHelper
import "../../../common_qml/Typography.js" as Typography

StyledDialog {
    id: editDialog
    objectName: "editBookDialog"
    title: "แก้ไขข้อมูลหนังสือและจำนวนเล่ม"
    width: Math.min(620, rootWindow ? rootWindow.width - 32 : 600)
    transientParent: rootWindow ? rootWindow : null
    standardButtons: Dialog.NoButton
    padding: 0

    property int targetBookId: 0
    property int currentTotalCopies: 1
    property int availableCopies: 1
    property int onLoanCopies: 0
    property int otherCopies: 0
    property int minAllowedCopies: 1
    property var rootWindow: null

    property alias editBookTitleInput: titleInput
    property alias editBookAuthorInput: authorInput
    property alias editBookIsbnInput: isbnInput
    property alias editBookCategoryCombo: categoryCombo
    property alias editBookCategoryModel: categoryModel
    property alias editBookShelfInput: shelfInput
    property alias editBookCopiesInput: copiesInput
    property alias editBookStatusText: statusText
    property alias chkNoIsbnEdit: chkNoIsbn

    signal saved()

    function loadCopiesBreakdown(bookId) {
        copiesListModel.clear()
        if (typeof librarianAdmin === "undefined" || !librarianAdmin) return
        var res = AdapterHelper.safeParseJson(librarianAdmin.getBookCopiesDetail(bookId), null, "EditBookDialog.loadCopiesBreakdown")
        if (res && res.ok && res.data) {
            editDialog.availableCopies = res.data.available_copies
            editDialog.onLoanCopies = res.data.on_loan_copies
            editDialog.otherCopies = res.data.other_copies || 0
            editDialog.currentTotalCopies = res.data.total_copies
            copiesInput.text = Math.max(1, res.data.total_copies).toString()
            var copies = res.data.copies || []
            var rank = 0
            for (var r = copies.length - 1; r >= 0; r--) {
                copies[r].remove_rank = copies[r].can_remove ? (++rank) : 0
            }
            editDialog.minAllowedCopies = Math.max(1, copies.length - rank)
            for (var i = 0; i < copies.length; i++) {
                copiesListModel.append(copies[i])
            }
        }
    }

    function parsedTargetCopies() {
        var raw = copiesInput.text.trim()
        if (!/^\d+$/.test(raw)) return -1
        return parseInt(raw, 10)
    }

    function isInvalidCopyInput() {
        return parsedTargetCopies() < 1
    }

    function stepCopies(delta) {
        var parsed = parsedTargetCopies()
        var cur = parsed >= 1 ? parsed : Math.max(1, editDialog.currentTotalCopies)
        var next = Math.max(1, cur + delta)
        copiesInput.text = next.toString()
    }

    function calculateDiff() {
        var parsed = parsedTargetCopies()
        if (parsed < 1) return 0
        return parsed - editDialog.currentTotalCopies
    }

    function isBelowOnLoan() {
        var parsed = parsedTargetCopies()
        if (parsed < 1) return false
        return parsed < editDialog.minAllowedCopies
    }

    function copyStatusLabel(st) {
        if (st === "available") return "ว่าง"
        if (st === "on_loan") return "ยืม"
        if (st === "lost") return "หาย"
        if (st === "damaged") return "ชำรุด"
        if (st === "retired") return "ยกเลิก"
        if (st === "disposed") return "จำหน่าย"
        return st || "อื่นๆ"
    }

    function copyStatusBgColor(st) {
        if (st === "available") return "#f1f5f9"
        if (st === "on_loan") return "#e0f2fe"
        if (st === "lost") return "#fef3c7"
        if (st === "damaged") return "#ffedd5"
        if (st === "retired") return "#f3f4f6"
        if (st === "disposed") return "#ffe4e6"
        return "#f1f5f9"
    }

    function copyStatusBorderColor(st) {
        if (st === "available") return "#cbd5e1"
        if (st === "on_loan") return "#7dd3fc"
        if (st === "lost") return "#fcd34d"
        if (st === "damaged") return "#fdba74"
        if (st === "retired") return "#d1d5db"
        if (st === "disposed") return "#fda4af"
        return "#cbd5e1"
    }

    function copyStatusTextColor(st) {
        if (st === "available") return "#0f766e"
        if (st === "on_loan") return "#0369a1"
        if (st === "lost") return "#92400e"
        if (st === "damaged") return "#9a3412"
        if (st === "retired") return "#4b5563"
        if (st === "disposed") return "#9f1239"
        return "#475569"
    }

    ColumnLayout {
        anchors.fill: parent
        spacing: 0

        // Custom Header
        Rectangle {
            Layout.fillWidth: true
            implicitHeight: Math.max(48, headerRow.implicitHeight + 16)
            Layout.preferredHeight: implicitHeight
            color: "#0f172a"
            radius: 12
            Rectangle {
                anchors.bottom: parent.bottom
                width: parent.width
                height: 12
                color: "#0f172a"
            }

            RowLayout {
                id: headerRow
                anchors.fill: parent
                anchors.leftMargin: 16
                anchors.rightMargin: 16
                spacing: 10

                Rectangle {
                    width: 30; height: 30; radius: 6
                    color: "#1e293b"
                    border.color: "#38bdf8"
                    Text {
                        anchors.centerIn: parent
                        text: "✏️"
                        font.pixelSize: 14
                    }
                }

                ColumnLayout {
                    Layout.fillWidth: true
                    spacing: 1
                    RowLayout {
                        Layout.fillWidth: true
                        spacing: 8
                        Text {
                            text: "แก้ไขข้อมูลหนังสือ & ปรับแก้จำนวนเล่ม"
                            color: "#ffffff"
                            font.bold: true
                            font.pixelSize: 14
                            Layout.fillWidth: true
                            elide: Text.ElideRight
                        }
                        Rectangle {
                            implicitHeight: Math.max(18, Math.round(bookIdText.implicitHeight + 6))
                            implicitWidth: Math.round(bookIdText.implicitWidth + 10)
                            Layout.preferredHeight: implicitHeight
                            Layout.preferredWidth: implicitWidth
                            radius: 9
                            color: "#0284c7"
                            Text {
                                id: bookIdText
                                anchors.centerIn: parent
                                text: "#" + editDialog.targetBookId
                                font.bold: true
                                font.pixelSize: 10
                                color: "#ffffff"
                            }
                        }
                    }
                    Text {
                        text: "แก้ไขรายละเอียดบรรณานุกรม และปรับแก้จำนวนเล่มเมื่อกรอกผิดพลาด"
                        color: "#94a3b8"
                        font.pixelSize: 11
                        Layout.fillWidth: true
                        elide: Text.ElideRight
                    }
                }

                StyledButton {
                    variant: StyledButton.Ghost
                    text: "✕"
                    flat: true
                    font.pixelSize: 13
                    implicitWidth: Math.max(32, Math.round(contentItem.implicitWidth + 14))
                    Layout.preferredWidth: implicitWidth
                    contentItem: Text {
                        text: "✕"
                        color: "#94a3b8"
                        font.bold: true
                        horizontalAlignment: Text.AlignHCenter
                        verticalAlignment: Text.AlignVCenter
                    }
                    onClicked: editDialog.close()
                }
            }
        }

        ScrollView {
            id: editScroll
            Layout.fillWidth: true
            Layout.maximumHeight: Math.max(220, (editDialog.rootWindow ? editDialog.rootWindow.height : 600) - 180)
            clip: true

            ColumnLayout {
                width: editScroll.availableWidth
                spacing: 12

                Item { height: 4 }

                // Section 1: Metadata Card
                Rectangle {
                    Layout.fillWidth: true
                    Layout.preferredHeight: metaCol.implicitHeight + 20
                    color: "#f8fafc"
                    radius: 8
                    border.color: "#e2e8f0"

                    ColumnLayout {
                        id: metaCol
                        anchors.fill: parent
                        anchors.margins: 12
                        spacing: 8

                        Text {
                            text: "📖 ข้อมูลบรรณานุกรม"
                            font.bold: true
                            font.pixelSize: 12
                            color: "#334155"
                        }

                        // Title
                        ColumnLayout {
                            Layout.fillWidth: true
                            spacing: 3
                            Text { text: "ชื่อหนังสือ *"; font.bold: true; font.pixelSize: 11; color: "#475569" }
                            StyledTextInput {
                                id: titleInput
                                objectName: "editBookTitleInput"
                                Layout.fillWidth: true
                                selectByMouse: true
                                font.pixelSize: 12
                            }
                        }

                        // Author & ISBN Grid
                        RowLayout {
                            Layout.fillWidth: true
                            spacing: 10
                            ColumnLayout {
                                Layout.fillWidth: true
                                spacing: 3
                                Text { text: "ผู้แต่ง (Author)"; font.bold: true; font.pixelSize: 11; color: "#475569" }
                                StyledTextInput {
                                    id: authorInput
                                    objectName: "editBookAuthorInput"
                                    Layout.fillWidth: true
                                    selectByMouse: true
                                    font.pixelSize: 12
                                }
                            }
                            ColumnLayout {
                                Layout.fillWidth: true
                                spacing: 3
                                Text { text: "ISBN"; font.bold: true; font.pixelSize: 11; color: "#475569" }
                                StyledTextInput {
                                    id: isbnInput
                                    objectName: "editBookIsbnInput"
                                    Layout.fillWidth: true
                                    selectByMouse: true
                                    font.pixelSize: 12
                                    enabled: !chkNoIsbn.checked
                                }
                                CheckBox {
                                    id: chkNoIsbn
                                    objectName: "chkNoIsbnEdit"
                                    text: "ไม่มี ISBN (No ISBN)"
                                    font.pixelSize: 12
                                    onCheckedChanged: {
                                        if (checked)
                                            isbnInput.text = "-"
                                        else if (isbnInput.text === "-")
                                            isbnInput.text = ""
                                    }
                                }
                            }
                        }

                        // Category & Shelf Grid
                        RowLayout {
                            Layout.fillWidth: true
                            spacing: 10
                            ColumnLayout {
                                Layout.fillWidth: true
                                spacing: 3
                                Text { text: "หมวดหมู่"; font.bold: true; font.pixelSize: 11; color: "#475569" }
                                StyledComboBox {
                                    id: categoryCombo
                                    objectName: "editBookCategoryCombo"
                                    Layout.fillWidth: true
                                    textRole: "name"
                                    model: ListModel { id: categoryModel }
                                }
                            }
                            ColumnLayout {
                                Layout.fillWidth: true
                                spacing: 3
                                Text { text: "ตำแหน่งชั้นวาง"; font.bold: true; font.pixelSize: 11; color: "#475569" }
                                StyledTextInput {
                                    id: shelfInput
                                    objectName: "editBookShelfInput"
                                    Layout.fillWidth: true
                                    selectByMouse: true
                                    font.pixelSize: 12
                                }
                            }
                        }
                    }
                }

                // Section 2: Inventory & Copy Correction Card
                Rectangle {
                    Layout.fillWidth: true
                    Layout.preferredHeight: copyCol.implicitHeight + 20
                    color: "#ffffff"
                    radius: 8
                    border.color: "#38bdf8"
                    border.width: 1.5

                    ColumnLayout {
                        id: copyCol
                        anchors.fill: parent
                        anchors.margins: 12
                        spacing: 8

                        RowLayout {
                            Layout.fillWidth: true
                            Text {
                                text: "📦 ปรับแก้จำนวนเล่มในคลัง (กรณีใส่ผิดพลาด)"
                                font.bold: true
                                font.pixelSize: 12
                                color: "#0369a1"
                            }
                            Item { Layout.fillWidth: true }
                            // Status pills
                            RowLayout {
                                spacing: 6
                                Rectangle {
                                    implicitHeight: Math.max(20, Math.round(availText.implicitHeight + 6))
                                    implicitWidth: Math.round(availText.implicitWidth + 12)
                                    Layout.preferredHeight: implicitHeight
                                    Layout.preferredWidth: implicitWidth
                                    radius: 4
                                    color: "#dcfce7"; border.color: "#86efac"
                                    Text { id: availText; anchors.centerIn: parent; text: "พร้อมยืม: " + editDialog.availableCopies; font.pixelSize: 9; font.bold: true; color: "#166534" }
                                }
                                Rectangle {
                                    implicitHeight: Math.max(20, Math.round(loanText.implicitHeight + 6))
                                    implicitWidth: Math.round(loanText.implicitWidth + 12)
                                    Layout.preferredHeight: implicitHeight
                                    Layout.preferredWidth: implicitWidth
                                    radius: 4
                                    color: "#e0f2fe"; border.color: "#7dd3fc"
                                    Text { id: loanText; anchors.centerIn: parent; text: "กำลังยืม: " + editDialog.onLoanCopies; font.pixelSize: 9; font.bold: true; color: "#0369a1" }
                                }
                                Rectangle {
                                    visible: editDialog.otherCopies > 0
                                    implicitHeight: Math.max(20, Math.round(otherText.implicitHeight + 6))
                                    implicitWidth: Math.round(otherText.implicitWidth + 12)
                                    Layout.preferredHeight: implicitHeight
                                    Layout.preferredWidth: implicitWidth
                                    radius: 4
                                    color: "#fef3c7"; border.color: "#fcd34d"
                                    Text { id: otherText; anchors.centerIn: parent; text: "อื่นๆ/ชำรุด/จำหน่าย: " + editDialog.otherCopies; font.pixelSize: 9; font.bold: true; color: "#92400e" }
                                }
                            }
                        }

                        // Copy Adjustment Stepper & Quick-buttons
                        ColumnLayout {
                            Layout.fillWidth: true
                            spacing: 6

                            Text {
                                text: "จำนวนเล่มที่ถูกต้อง:"
                                font.bold: true
                                font.pixelSize: 11
                                color: "#334155"
                            }

                            RowLayout {
                                Layout.fillWidth: true
                                spacing: 6

                                StyledButton {
                                    variant: StyledButton.Neutral
                                    text: "−"
                                    implicitWidth: Math.max(32, Math.round(contentItem.implicitWidth + 16))
                                    implicitHeight: Math.max(32, Math.round(contentItem.implicitHeight + 10))
                                    Layout.preferredWidth: implicitWidth
                                    Layout.preferredHeight: implicitHeight
                                    font.bold: true
                                    font.pixelSize: 14
                                    onClicked: editDialog.stepCopies(-1)
                                }

                                StyledTextInput {
                                    id: copiesInput
                                    objectName: "editBookCopiesInput"
                                    Layout.preferredWidth: Math.max(64, Math.round(font.pixelSize * 4.0))
                                    Layout.preferredHeight: implicitHeight
                                    text: "1"
                                    horizontalAlignment: TextInput.AlignLeft
                                    font.bold: true
                                    font.pixelSize: 13
                                    validator: IntValidator { bottom: 1; top: 99 }
                                    selectByMouse: true
                                    background: Rectangle {
                                        implicitHeight: copiesInput.implicitHeight
                                        border.color: editDialog.isBelowOnLoan() ? "#ef4444" : (copiesInput.activeFocus ? "#2563eb" : "#cbd5e1")
                                        border.width: editDialog.isBelowOnLoan() ? 2 : 1
                                        radius: 6
                                        color: "#ffffff"
                                    }
                                }

                                StyledButton {
                                    variant: StyledButton.Neutral
                                    text: "+"
                                    implicitWidth: Math.max(32, Math.round(contentItem.implicitWidth + 16))
                                    implicitHeight: Math.max(32, Math.round(contentItem.implicitHeight + 10))
                                    Layout.preferredWidth: implicitWidth
                                    Layout.preferredHeight: implicitHeight
                                    font.bold: true
                                    font.pixelSize: 14
                                    onClicked: editDialog.stepCopies(1)
                                }

                                Item { Layout.preferredWidth: 6 }

                                StyledButton {
                                    variant: StyledButton.Neutral
                                    text: "+1"
                                    implicitWidth: Math.max(36, Math.round(contentItem.implicitWidth + 14))
                                    implicitHeight: Math.max(28, Math.round(contentItem.implicitHeight + 10))
                                    Layout.preferredWidth: implicitWidth
                                    Layout.preferredHeight: implicitHeight
                                    font.pixelSize: 10
                                    onClicked: editDialog.stepCopies(1)
                                }
                                StyledButton {
                                    variant: StyledButton.Neutral
                                    text: "+5"
                                    implicitWidth: Math.max(36, Math.round(contentItem.implicitWidth + 14))
                                    implicitHeight: Math.max(28, Math.round(contentItem.implicitHeight + 10))
                                    Layout.preferredWidth: implicitWidth
                                    Layout.preferredHeight: implicitHeight
                                    font.pixelSize: 10
                                    onClicked: editDialog.stepCopies(5)
                                }
                                StyledButton {
                                    variant: StyledButton.Neutral
                                    text: "-1"
                                    implicitWidth: Math.max(36, Math.round(contentItem.implicitWidth + 14))
                                    implicitHeight: Math.max(28, Math.round(contentItem.implicitHeight + 10))
                                    Layout.preferredWidth: implicitWidth
                                    Layout.preferredHeight: implicitHeight
                                    font.pixelSize: 10
                                    enabled: (parseInt(copiesInput.text) || 1) > 1
                                    onClicked: editDialog.stepCopies(-1)
                                }

                                Item { Layout.fillWidth: true }
                            }
                        }

                        // Live Action Feedback Banner
                        Rectangle {
                            Layout.fillWidth: true
                            implicitHeight: Math.max(34, bannerRow.implicitHeight + 12)
                            radius: 6
                            color: {
                                if (editDialog.isInvalidCopyInput() || editDialog.isBelowOnLoan()) return "#fee2e2"
                                var d = editDialog.calculateDiff()
                                if (d > 0) return "#f0fdf4"
                                if (d < 0) return "#fffbeb"
                                return "#f1f5f9"
                            }
                            border.color: {
                                if (editDialog.isInvalidCopyInput() || editDialog.isBelowOnLoan()) return "#fca5a5"
                                var d = editDialog.calculateDiff()
                                if (d > 0) return "#bbf7d0"
                                if (d < 0) return "#fde68a"
                                return "#cbd5e1"
                            }

                            RowLayout {
                                id: bannerRow
                                anchors.fill: parent
                                anchors.leftMargin: 10
                                anchors.rightMargin: 10
                                spacing: 6
                                Text {
                                    text: {
                                        if (editDialog.isInvalidCopyInput() || editDialog.isBelowOnLoan()) return "⛔"
                                        var d = editDialog.calculateDiff()
                                        if (d > 0) return "📈"
                                        if (d < 0) return "⚠️"
                                        return "ℹ️"
                                    }
                                    font.pixelSize: 11
                                }
                                Text {
                                    Layout.fillWidth: true
                                    font.pixelSize: 10
                                    font.bold: true
                                    wrapMode: Text.Wrap
                                    color: {
                                        if (editDialog.isInvalidCopyInput() || editDialog.isBelowOnLoan()) return "#991b1b"
                                        var d = editDialog.calculateDiff()
                                        if (d > 0) return "#166534"
                                        if (d < 0) return "#92400e"
                                        return "#475569"
                                    }
                                    text: {
                                        if (editDialog.isInvalidCopyInput()) {
                                            return "จำนวนเล่มต้องมีอย่างน้อย 1 เล่ม"
                                        }
                                        if (editDialog.isBelowOnLoan()) {
                                            return "ไม่สามารถลดต่ำกว่า " + editDialog.minAllowedCopies + " เล่มได้ เนื่องจากติดการยืมหรือมีประวัติการยืมแล้ว"
                                        }
                                        var d = editDialog.calculateDiff()
                                        if (d > 0) {
                                            return "เพิ่ม " + d + " เล่ม: ระบบจะสร้างรหัสบาร์โค้ดใหม่ต่อท้ายให้อัตโนมัติ"
                                        } else if (d < 0) {
                                            return "ลด " + Math.abs(d) + " เล่ม (แก้ไขกรอกผิด): ระบบจะลบบาร์โค้ดเล่มว่างล่าสุดออกจากระบบอย่างปลอดภัย"
                                        }
                                        return "จำนวนเล่มคงเดิม (" + editDialog.currentTotalCopies + " เล่ม)"
                                    }
                                }
                            }
                        }

                        // Barcode Tray Preview
                        Text {
                            text: "บาร์โค้ดประจำเล่มในระบบตอนนี้:"
                            font.bold: true
                            font.pixelSize: 10
                            color: "#64748b"
                        }

                        Flow {
                            Layout.fillWidth: true
                            spacing: 6
                            Repeater {
                                model: ListModel { id: copiesListModel }
                                delegate: Rectangle {
                                    implicitHeight: Math.max(24, Math.round(bcRow.implicitHeight + 6))
                                    height: implicitHeight
                                    implicitWidth: Math.round(bcRow.implicitWidth + 12)
                                    width: implicitWidth
                                    radius: 4
                                    Component.onCompleted: Typography.applyToItem(this)
                                    property bool willBeRemoved: {
                                        var d = editDialog.calculateDiff()
                                        if (d >= 0) return false
                                        return model.remove_rank > 0 && model.remove_rank <= Math.abs(d)
                                    }
                                    color: willBeRemoved ? "#fee2e2" : editDialog.copyStatusBgColor(model.status)
                                    border.color: willBeRemoved ? "#ef4444" : editDialog.copyStatusBorderColor(model.status)

                                    RowLayout {
                                        id: bcRow
                                        anchors.centerIn: parent
                                        spacing: 4
                                        Text {
                                            text: model.barcode
                                            font.pixelSize: Math.max(9, Math.round(10 * (typeof window !== "undefined" && window.fontScale ? window.fontScale : 1.0)))
                                            font.family: "monospace"
                                            font.strikeout: willBeRemoved
                                            color: willBeRemoved ? "#b91c1c" : editDialog.copyStatusTextColor(model.status)
                                        }
                                        Text {
                                            text: willBeRemoved ? "ลบ" : editDialog.copyStatusLabel(model.status)
                                            font.pixelSize: Math.max(8, Math.round(8 * (typeof window !== "undefined" && window.fontScale ? window.fontScale : 1.0)))
                                            font.bold: true
                                            color: willBeRemoved ? "#991b1b" : editDialog.copyStatusTextColor(model.status)
                                        }
                                    }
                                }
                            }
                        }
                    }
                }

                // Error / Status Text
                Text {
                    id: statusText
                    objectName: "editBookStatusText"
                    Layout.fillWidth: true
                    text: ""
                    font.pixelSize: 11
                    font.bold: true
                    wrapMode: Text.Wrap
                    color: text.indexOf("✗") !== -1 ? "#ef4444" : "#10b981"
                    visible: text !== ""
                }

                Item { height: 4 }
            }
        }

        // Dialog Footer Actions
        Rectangle {
            Layout.fillWidth: true
            implicitHeight: Math.max(48, footerRow.implicitHeight + 16)
            Layout.preferredHeight: implicitHeight
            color: "#f8fafc"
            border.color: "#e2e8f0"
            radius: 12
            Rectangle {
                anchors.top: parent.top
                width: parent.width
                height: 12
                color: "#f8fafc"
            }

            RowLayout {
                id: footerRow
                anchors.fill: parent
                anchors.leftMargin: 16
                anchors.rightMargin: 16
                spacing: 10

                Item { Layout.fillWidth: true }

                StyledButton {
                    variant: StyledButton.Neutral
                    text: "ยกเลิก"
                    Layout.preferredWidth: Math.max(90, implicitWidth)
                    implicitHeight: Math.max(36, Math.round(contentItem.implicitHeight + 12))
                    onClicked: editDialog.close()
                }

                StyledButton {
                    variant: StyledButton.Primary
                    
                    text: "💾 บันทึกข้อมูลและปรับปรุงจำนวน"
                    highlighted: true
                    Layout.preferredWidth: Math.max(220, implicitWidth)
                    implicitHeight: Math.max(36, Math.round(contentItem.implicitHeight + 12))
                    font.bold: true
                    enabled: !editDialog.isInvalidCopyInput() && !editDialog.isBelowOnLoan()
                    onClicked: {
                        if (editDialog.rootWindow) {
                            editDialog.rootWindow.submitEditBook()
                        } else {
                            editDialog.saved()
                        }
                    }
                }
            }
        }
    }
}
