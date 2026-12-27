import QtQuick 2.15
import QtQuick.Layouts 1.15
import "Theme.js" as Theme

ColumnLayout {
    id: root

    property string labelText: ""
    property color labelColor: Theme.textStrong
    property bool labelBold: true
    property int labelFontSize: 13
    property alias label: fieldLabel
    default property alias contentData: fieldContent.data

    spacing: 4
    Layout.fillWidth: true

    Text {
        id: fieldLabel
        text: root.labelText
        color: root.labelColor
        font.bold: root.labelBold
        font.pixelSize: root.labelFontSize
        wrapMode: Text.Wrap
        visible: text !== ""
        Layout.fillWidth: true
    }

    ColumnLayout {
        id: fieldContent
        Layout.fillWidth: true
        spacing: 4
    }
}
