import QtQuick 2.15
import QtQuick.Layouts 1.15
import "Theme.js" as Theme

SurfaceCard {
    id: root

    property string iconText: ""
    property string titleText: ""
    property string descriptionText: ""
    property int titleFontSize: 18
    property int descriptionFontSize: 13
    default property alias actionsData: actionsSlot.data

    cardColor: Theme.surfaceSubtle
    cardBorderColor: Theme.borderDefault
    padding: 24
    Layout.fillWidth: true
    implicitHeight: Math.max(160, Math.round(contentItem.implicitHeight + padding * 2))
    height: implicitHeight

    Text {
        text: root.iconText
        visible: text !== ""
        font.pixelSize: root.titleFontSize + 6
        horizontalAlignment: Text.AlignHCenter
        Layout.fillWidth: true
    }

    Text {
        text: root.titleText
        visible: text !== ""
        font.bold: true
        font.pixelSize: root.titleFontSize
        color: Theme.textStrong
        wrapMode: Text.Wrap
        horizontalAlignment: Text.AlignHCenter
        Layout.fillWidth: true
    }

    Text {
        text: root.descriptionText
        visible: text !== ""
        font.pixelSize: root.descriptionFontSize
        color: Theme.textMuted
        wrapMode: Text.Wrap
        horizontalAlignment: Text.AlignHCenter
        Layout.fillWidth: true
    }

    ColumnLayout {
        id: actionsSlot
        Layout.fillWidth: true
        spacing: 8
    }
}
