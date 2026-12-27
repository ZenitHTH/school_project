import QtQuick 2.15
import QtQuick.Layouts 1.15
import "Theme.js" as Theme

Rectangle {
    id: root

    property int padding: 16
    property color cardColor: Theme.surfaceWhite
    property color cardBorderColor: Theme.borderSubtle
    property int cardBorderWidth: 1
    property alias contentItem: body
    default property alias contentData: body.data

    color: cardColor
    border.color: cardBorderColor
    border.width: cardBorderWidth
    radius: 10
    clip: true
    implicitHeight: Math.max(0, Math.round(body.implicitHeight + padding * 2))

    ColumnLayout {
        id: body
        anchors.fill: parent
        anchors.margins: root.padding
        spacing: 8
    }
}
