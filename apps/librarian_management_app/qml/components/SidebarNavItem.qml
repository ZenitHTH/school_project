import QtQuick 2.15
import QtQuick.Controls 2.15
import QtQuick.Layouts 1.15
import "../../../common_qml"

StyledButton {
    id: navBtnRoot
    variant: StyledButton.Ghost

    property string iconText: ""
    property string labelText: ""
    property bool active: false
    property bool collapsed: false
    property bool indented: false
    property int textElideMode: navLabel.elide
    property bool textClip: navLabel.clip

    text: collapsed ? iconText : (iconText ? (iconText + "  " + labelText) : labelText)
    Layout.fillWidth: true
    implicitHeight: Math.max(38, Math.round(navLabel.implicitHeight + 14))
    Layout.preferredHeight: implicitHeight

    ToolTip.visible: navBtnRoot.collapsed && navBtnRoot.hovered
    ToolTip.delay: 250
    ToolTip.text: navBtnRoot.labelText

    contentItem: RowLayout {
        spacing: 8
        Item {
            Layout.preferredWidth: (!navBtnRoot.collapsed && navBtnRoot.indented) ? 6 : 0
            Layout.preferredHeight: 1
        }
        Text {
            id: navIcon
            text: navBtnRoot.iconText
            font.pixelSize: Math.max(13, navLabel.font.pixelSize)
            color: navBtnRoot.active ? "#38bdf8" : (navBtnRoot.hovered ? "#ffffff" : "#94a3b8")
            horizontalAlignment: Text.AlignHCenter
            verticalAlignment: Text.AlignVCenter
            Layout.alignment: Qt.AlignVCenter
            Layout.fillWidth: navBtnRoot.collapsed
            visible: navBtnRoot.iconText !== ""
        }
        Text {
            id: navLabel
            objectName: "navBtnText"
            text: navBtnRoot.labelText
            color: navBtnRoot.active ? "#f8fafc" : (navBtnRoot.hovered ? "#ffffff" : "#cbd5e1")
            font.pixelSize: 13
            font.bold: navBtnRoot.active
            horizontalAlignment: Text.AlignLeft
            verticalAlignment: Text.AlignVCenter
            elide: Text.ElideRight
            clip: true
            Layout.fillWidth: true
            visible: !navBtnRoot.collapsed
        }
    }

    background: Rectangle {
        implicitHeight: navBtnRoot.implicitHeight
        radius: 6
        color: navBtnRoot.active ? "#1e293b" : (navBtnRoot.hovered ? "#1e293b" : "transparent")
        border.color: navBtnRoot.active ? "#0284c7" : "transparent"
        border.width: navBtnRoot.active ? 1 : 0

        Rectangle {
            visible: navBtnRoot.active
            width: 3
            height: Math.max(16, parent.height - 12)
            radius: 2
            color: "#38bdf8"
            anchors.left: parent.left
            anchors.leftMargin: 3
            anchors.verticalCenter: parent.verticalCenter
        }
    }
}
