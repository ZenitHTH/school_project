import QtQuick 2.15
import QtQuick.Controls 2.15
import QtQuick.Layouts 1.15
import "../../../common_qml"
import "../../../common_qml/Theme.js" as Theme

Rectangle {
    id: root
    objectName: "bookTransferSettingsView"
    color: Theme.surfaceSubtle

    property alias bookTransferCard: bookTransferCard

    signal exportRequested(string path, string fmt)
    signal previewRequested(string path, string mode)
    signal importRequested(string path, string mode)

    ScrollView {
        id: scrollPane
        anchors.fill: parent
        anchors.margins: 24
        clip: true

        ColumnLayout {
            width: scrollPane.availableWidth
            spacing: 16

            Text {
                text: "ส่งออก / นำเข้าฐานข้อมูล (Export & Import Database)"
                font.bold: true
                font.pixelSize: 22
                color: Theme.textStrong
                Layout.fillWidth: true
                wrapMode: Text.Wrap
            }

            Text {
                text: "สำรอง ส่งออก และนำเข้าฐานข้อมูลหมวดหมู่ หนังสือ และบาร์โค้ด (.sqlite / .xlsx) พร้อมตรวจสอบ SHA-256 และ Diff ก่อนบันทึก"
                font.pixelSize: 13
                color: Theme.textMuted
                Layout.fillWidth: true
                wrapMode: Text.Wrap
            }

            DatabaseTransferCard {
                id: bookTransferCard
                objectName: "bookTransferCard"
                visible: true
                onExportRequested: function(path, fmt) { root.exportRequested(path, fmt) }
                onPreviewRequested: function(path, mode) { root.previewRequested(path, mode) }
                onImportRequested: function(path, mode) { root.importRequested(path, mode) }
            }
        }
    }
}
