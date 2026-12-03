import QtQuick 2.15
import QtQuick.Controls 2.15
import QtQuick.Layouts 1.15

ColumnLayout {
    id: groupRoot
    Layout.fillWidth: true
    spacing: 2

    property string groupIcon: ""
    property string title: ""
    property bool expanded: true
    property bool collapsedRail: false
    property bool hasActiveChild: false
    property bool showTopDivider: false
    default property alias items: itemsColumn.data

    Rectangle {
        Layout.fillWidth: true
        Layout.topMargin: 4
        Layout.bottomMargin: 4
        height: 1
        color: "#1e293b"
        visible: groupRoot.collapsedRail && groupRoot.showTopDivider
    }

    Rectangle {
        id: headerBtn
        objectName: groupRoot.objectName ? (groupRoot.objectName + "Header") : "sidebarGroupHeader"
        visible: !groupRoot.collapsedRail
        Layout.fillWidth: true
        implicitHeight: Math.max(32, Math.round(headerText.implicitHeight + 12))
        Layout.preferredHeight: implicitHeight
        radius: 6
        color: headerMouse.containsMouse ? "#1e293b" : "transparent"

        RowLayout {
            anchors.fill: parent
            anchors.leftMargin: 8
            anchors.rightMargin: 8
            spacing: 6

            Text {
                text: groupRoot.groupIcon
                font.pixelSize: Math.max(12, headerText.font.pixelSize)
                verticalAlignment: Text.AlignVCenter
                visible: groupRoot.groupIcon !== ""
            }
            Text {
                id: headerText
                text: groupRoot.title
                color: groupRoot.hasActiveChild ? "#38bdf8" : "#94a3b8"
                font.pixelSize: 12
                font.bold: true
                elide: Text.ElideRight
                clip: true
                verticalAlignment: Text.AlignVCenter
                Layout.fillWidth: true
            }
            Rectangle {
                visible: !groupRoot.expanded && groupRoot.hasActiveChild
                width: 6
                height: 6
                radius: 3
                color: "#38bdf8"
            }
            Text {
                id: chevronText
                text: groupRoot.expanded ? "▾" : "▸"
                color: headerMouse.containsMouse ? "#e2e8f0" : "#64748b"
                font.pixelSize: Math.max(11, headerText.font.pixelSize)
                verticalAlignment: Text.AlignVCenter
            }
        }

        MouseArea {
            id: headerMouse
            anchors.fill: parent
            hoverEnabled: true
            cursorShape: Qt.PointingHandCursor
            onClicked: groupRoot.expanded = !groupRoot.expanded
        }
    }

    ColumnLayout {
        id: itemsColumn
        Layout.fillWidth: true
        spacing: 2
        visible: groupRoot.collapsedRail || groupRoot.expanded
    }
}
