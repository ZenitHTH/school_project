import QtQuick 2.15
import "Theme.js" as Theme

Rectangle {
    id: root

    property string text: ""
    property color backgroundColor: Theme.surfaceHover
    property color textColor: Theme.textSecondary
    property color borderColor: "transparent"
    property int borderWidth: 0
    property int fontSize: 11
    property bool bold: true
    property int horizontalPadding: 12
    property int verticalPadding: 4
    property int minHeight: 26
    property int minWidth: 0
    property int elideMode: Text.ElideRight
    property alias label: badgeText

    color: backgroundColor
    border.color: borderColor
    border.width: borderWidth
    implicitWidth: Math.max(minWidth, Math.round(badgeText.implicitWidth + horizontalPadding * 2))
    implicitHeight: Math.max(minHeight, Math.round(badgeText.implicitHeight + verticalPadding * 2))
    height: implicitHeight
    radius: Math.round(implicitHeight / 2)
    clip: true

    Text {
        id: badgeText
        anchors.fill: parent
        anchors.leftMargin: root.horizontalPadding
        anchors.rightMargin: root.horizontalPadding
        text: root.text
        color: root.textColor
        font.pixelSize: root.fontSize
        font.bold: root.bold
        horizontalAlignment: Text.AlignHCenter
        verticalAlignment: Text.AlignVCenter
        elide: root.elideMode
    }
}
