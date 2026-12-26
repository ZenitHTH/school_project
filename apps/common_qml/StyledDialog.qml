import QtQuick 2.15
import QtQuick.Controls 2.15
import QtQuick.Layouts 1.15
import QtQuick.Window 2.15
import "Theme.js" as Theme

Window {
    id: root
    flags: Qt.Dialog | Qt.WindowTitleHint | Qt.WindowSystemMenuHint | Qt.WindowCloseButtonHint
    modality: root.modal ? Qt.WindowModal : Qt.NonModal
    visible: false
    color: Theme.surfaceWhite
    width: implicitWidth
    height: implicitHeight
    minimumWidth: Math.min(280, Math.max(160, implicitWidth))
    minimumHeight: 120

    property bool modal: true
    property int standardButtons: Dialog.Ok | Dialog.Cancel
    property int closePolicy: Popup.CloseOnEscape
    property int padding: 16
    property int topPadding: padding > 0 ? Math.min(12, padding) : 0
    property int bottomPadding: padding
    property int leftPadding: padding
    property int rightPadding: padding
    property int implicitWidth: 440
    property int implicitHeight: 200
    readonly property bool opened: visible
    property bool _closingProgrammatically: false
    property bool _openingViaMethod: false
    property bool _suppressVisibleSignal: false

    default property alias contentData: contentArea.data

    signal aboutToShow()
    signal accepted()
    signal rejected()
    signal closed()

    function _computeContentHeight() {
        var ch = 0
        var kids = contentArea.children
        for (var i = 0; i < kids.length; ++i) {
            var k = kids[i]
            if (!k || k.visible === false) continue
            var ih = (typeof k.implicitHeight === "number" && k.implicitHeight > 0) ? k.implicitHeight : 0
            var h = (ih === 0 && typeof k.height === "number" && k.height > 0 && !(k.anchors && k.anchors.fill)) ? k.height : 0
            ch = Math.max(ch, ih, h)
        }
        return ch
    }

    function _updateImplicitHeight() {
        var ch = _computeContentHeight()
        var fh = footerBar.visible ? footerBar.implicitHeight : 0
        var target = Math.max(120, ch + fh + root.topPadding + root.bottomPadding)
        var maxH = (Screen && Screen.desktopAvailableHeight > 0)
            ? Math.max(240, Screen.desktopAvailableHeight - 80)
            : 900
        if (root.transientParent && root.transientParent.height > 200) {
            maxH = Math.min(maxH, root.transientParent.height)
        }
        var clamped = Math.min(maxH, target)
        root.implicitHeight = clamped
        root.height = clamped
    }

    function _centerWindow() {
        var tp = root.transientParent
        if (tp && tp.width > 0 && tp.height > 0) {
            root.x = Math.round(tp.x + (tp.width - root.width) / 2)
            root.y = Math.round(tp.y + (tp.height - root.height) / 2)
        } else if (Screen && Screen.desktopAvailableWidth > 0 && Screen.desktopAvailableHeight > 0) {
            root.x = Math.round(Screen.virtualX + (Screen.desktopAvailableWidth - root.width) / 2)
            root.y = Math.round(Screen.virtualY + (Screen.desktopAvailableHeight - root.height) / 2)
        }
    }

    function open() {
        root._openingViaMethod = true
        root.aboutToShow()
        root._updateImplicitHeight()
        root._centerWindow()
        root.visible = true
        root._openingViaMethod = false
        if (typeof root.raise === "function") root.raise()
        if (typeof root.requestActivate === "function") root.requestActivate()
    }

    function close() {
        if (!root.visible) return
        root._closingProgrammatically = true
        root._suppressVisibleSignal = true
        root.visible = false
        root._suppressVisibleSignal = false
        root._closingProgrammatically = false
        root.closed()
    }

    function accept() {
        if (root._closingProgrammatically) return
        root._closingProgrammatically = true
        var wasVisible = root.visible
        if (wasVisible) {
            root._suppressVisibleSignal = true
            root.visible = false
            root._suppressVisibleSignal = false
        }
        root._closingProgrammatically = false
        if (wasVisible) root.closed()
        root.accepted()
    }

    function reject() {
        if (root._closingProgrammatically) return
        root._closingProgrammatically = true
        var wasVisible = root.visible
        if (wasVisible) {
            root._suppressVisibleSignal = true
            root.visible = false
            root._suppressVisibleSignal = false
        }
        root._closingProgrammatically = false
        if (wasVisible) root.closed()
        root.rejected()
    }

    onVisibleChanged: {
        if (root.visible && !root._openingViaMethod) {
            root.aboutToShow()
            root._updateImplicitHeight()
            root._centerWindow()
        } else if (!root.visible && !root._suppressVisibleSignal && !root._closingProgrammatically) {
            root.closed()
        }
    }

    onClosing: function(closeEvent) {
        if (!root._closingProgrammatically) {
            root._suppressVisibleSignal = true
            root.rejected()
            root.closed()
            root._suppressVisibleSignal = false
        }
    }

    Component.onDestruction: {
        if (root.visible) {
            root._closingProgrammatically = true
            root._suppressVisibleSignal = true
            root.visible = false
        }
    }

    data: [
        Shortcut {
            sequence: "Escape"
            enabled: root.visible && ((root.closePolicy & Popup.CloseOnEscape) !== 0)
            onActivated: root.reject()
        },

        ColumnLayout {
            id: rootLayout
            anchors.fill: parent
            spacing: 0

            Item {
                id: contentArea
                Layout.fillWidth: true
                Layout.fillHeight: true
                Layout.topMargin: root.topPadding
                Layout.bottomMargin: root.bottomPadding
                Layout.leftMargin: root.leftPadding
                Layout.rightMargin: root.rightPadding

                onChildrenRectChanged: {
                    if (root.visible) root._updateImplicitHeight()
                }
            }

            Rectangle {
                Layout.fillWidth: true
                implicitHeight: 1
                height: 1
                color: Theme.borderSubtle
                visible: footerBar.visible
            }

            Item {
                id: footerBar
                Layout.fillWidth: true
                visible: (root.standardButtons & (Dialog.Ok | Dialog.Cancel)) !== 0
                implicitHeight: visible ? footerRow.implicitHeight + 20 : 0
                Layout.preferredHeight: implicitHeight

                RowLayout {
                    id: footerRow
                    width: Math.min(implicitWidth, Math.max(0, parent.width - 32))
                    anchors.right: parent.right
                    anchors.rightMargin: 16
                    anchors.verticalCenter: parent.verticalCenter
                    spacing: 8

                    StyledButton {
                        objectName: "dialogCancelButton"
                        variant: StyledButton.Neutral
                        visible: (root.standardButtons & Dialog.Cancel) !== 0
                        text: qsTr("Cancel")
                        font.pixelSize: 13
                        onClicked: root.reject()
                    }

                    StyledButton {
                        objectName: "dialogOkButton"
                        variant: StyledButton.Primary
                        visible: (root.standardButtons & Dialog.Ok) !== 0
                        text: qsTr("OK")
                        font.pixelSize: 13
                        onClicked: root.accept()
                    }
                }
            }
        }
    ]
}
