import QtQuick 2.15
import QtQuick.Controls 2.15
import QtQuick.Layouts 1.15
import "../../../common_qml/Typography.js" as Typography
import "../../../common_qml/AdapterHelper.js" as AdapterHelper
import "../../../common_qml"

Rectangle {
    id: root
    color: "#ffffff"

    property real baseFontSize: 13
    property alias btnPromote: btnPromote
    property alias promoteResultText: promoteResultText
    property alias sourceYearInput: sourceYearInput
    property alias sourceSemCombo: sourceSemCombo
    property alias targetYearInput: targetYearInput
    property alias targetSemCombo: targetSemCombo

    function _toCeYear(raw) {
        var yr = parseInt(raw, 10)
        if (isNaN(yr) || yr <= 0) return 0
        return yr > 2400 ? (yr - 543) : yr
    }

    function _loadDefaultTerms() {
        var ceYear = (new Date()).getFullYear()
        var sem = 1
        if (typeof studentAdmin !== "undefined" && studentAdmin && typeof studentAdmin.getLatestEnrollmentTerm === "function") {
            var term = AdapterHelper.safeParseJson(studentAdmin.getLatestEnrollmentTerm(), null, "BulkPromotionView._loadDefaultTerms")
            if (term && term.academic_year) {
                ceYear = term.academic_year > 2400 ? (term.academic_year - 543) : term.academic_year
            }
            if (term && (term.semester === 1 || term.semester === 2)) {
                sem = term.semester
            }
        }
        var beYear = ceYear + 543
        sourceYearInput.text = beYear.toString()
        sourceSemCombo.currentIndex = sem === 2 ? 1 : 0
        targetYearInput.text = (beYear + 1).toString()
        targetSemCombo.currentIndex = 0
    }

    Component.onCompleted: _loadDefaultTerms()

    ColumnLayout {
        anchors.fill: parent
        anchors.margins: 24
        spacing: 16

        Text {
            text: "การเลื่อนชั้นเรียนประจำปีการศึกษา (Bulk Promotion)"
            font.bold: true
            font.pixelSize: Math.max(20, Math.round(22 * (window.fontScale || 1.0)))
            color: "#0f172a"
            wrapMode: Text.Wrap
            Layout.fillWidth: true
        }

        Text {
            text: "ระบบจะทำการเลื่อนชั้นนักเรียนที่สถานะ 'ปกติ' ทั้งหมดจาก ม.1 -> ม.2, ม.2 -> ม.3 ... ม.5 -> ม.6 และจบการศึกษา ม.6"
            color: "#475569"
            font.pixelSize: Math.max(12, Math.round(13 * (window.fontScale || 1.0)))
            wrapMode: Text.Wrap
            Layout.fillWidth: true
        }

        Flow {
            Layout.fillWidth: true
            spacing: 16

            RowLayout {
                spacing: 8
                Text {
                    text: "จากปีการศึกษา (พ.ศ.):"
                    font.pixelSize: Math.max(12, root.baseFontSize)
                    color: "#334155"
                }
                StyledTextInput {
                    id: sourceYearInput
                    objectName: "sourceYearInput"
                    Layout.preferredWidth: 100
                    inputMethodHints: Qt.ImhDigitsOnly
                    placeholderText: "พ.ศ."
                }
                Text {
                    text: "ภาคเรียน:"
                    font.pixelSize: Math.max(12, root.baseFontSize)
                    color: "#334155"
                }
                StyledComboBox {
                    id: sourceSemCombo
                    objectName: "sourceSemCombo"
                    Layout.preferredWidth: 72
                    model: ["1", "2"]
                }
            }

            RowLayout {
                spacing: 8
                Text {
                    text: "ไปยังปีการศึกษา (พ.ศ.):"
                    font.pixelSize: Math.max(12, root.baseFontSize)
                    color: "#334155"
                }
                StyledTextInput {
                    id: targetYearInput
                    objectName: "targetYearInput"
                    Layout.preferredWidth: 100
                    inputMethodHints: Qt.ImhDigitsOnly
                    placeholderText: "พ.ศ."
                }
                Text {
                    text: "ภาคเรียน:"
                    font.pixelSize: Math.max(12, root.baseFontSize)
                    color: "#334155"
                }
                StyledComboBox {
                    id: targetSemCombo
                    objectName: "targetSemCombo"
                    Layout.preferredWidth: 72
                    model: ["1", "2"]
                }
            }
        }

        StyledButton {
            id: btnPromote
            objectName: "btnPromote"
            variant: StyledButton.Primary
            text: "ยืนยันและดำเนินการเลื่อนชั้น"
            highlighted: true
            onClicked: {
                var srcYear = root._toCeYear(sourceYearInput.text)
                var tgtYear = root._toCeYear(targetYearInput.text)
                var srcSem = parseInt(sourceSemCombo.currentText, 10) || 1
                var tgtSem = parseInt(targetSemCombo.currentText, 10) || 1
                if (!srcYear || !tgtYear) {
                    promoteResultText.isError = true
                    promoteResultText.text = "เกิดข้อผิดพลาด: กรุณาระบุปีการศึกษาให้ถูกต้อง"
                    return
                }
                var res = JSON.parse(studentAdmin.bulkPromote(srcYear, srcSem, tgtYear, tgtSem, "Admin"))
                promoteResultText.isError = !res.ok
                promoteResultText.text = res.ok
                    ? ("สำเร็จ: เลื่อนชั้น " + res.data.promoted_count + " คน, สำเร็จการศึกษา " + res.data.graduated_count + " คน")
                    : ("เกิดข้อผิดพลาด: " + res.error)
            }
        }

        Text {
            id: promoteResultText
            objectName: "promoteResultText"
            property bool isError: false
            font.pixelSize: Math.max(13, root.baseFontSize)
            color: isError ? "#dc2626" : "#059669"
            wrapMode: Text.Wrap
            Layout.fillWidth: true
        }

        Item { Layout.fillHeight: true }
    }
}
