import QtQuick 2.15
import QtQuick.Controls 2.15
import QtQuick.Layouts 1.15
import "../../../common_qml"
import "../../../common_qml/Theme.js" as Theme

Rectangle {
    id: root
    objectName: "lanServerSettingsView"
    color: Theme.surfaceSubtle

    property alias lanServerCard: lanServerCard

    function refreshLanServerInfo() {
        lanServerCard.refreshFromAdapter()
    }

    ScrollView {
        id: scrollPane
        anchors.fill: parent
        anchors.margins: 24
        clip: true

        ColumnLayout {
            width: scrollPane.availableWidth
            spacing: 16

            Text {
                text: "ตั้งค่าเซิร์ฟเวอร์ (LAN Server & Self-Service Booth)"
                font.bold: true
                font.pixelSize: 22
                color: Theme.textStrong
                Layout.fillWidth: true
                wrapMode: Text.Wrap
            }

            Text {
                text: "จัดการพอร์ตเครือข่าย โทเคนยืนยันตัวตน และสถานะเซิร์ฟเวอร์สำหรับเชื่อมต่อจุดบริการยืม-คืนอัตโนมัติ (Booth)"
                font.pixelSize: 13
                color: Theme.textMuted
                Layout.fillWidth: true
                wrapMode: Text.Wrap
            }

            SettingsLanServerCard {
                id: lanServerCard
                objectName: "lanServerCard"
                visible: true
            }
        }
    }
}
