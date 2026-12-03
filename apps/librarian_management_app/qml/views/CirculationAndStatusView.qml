import QtQuick 2.15
import QtQuick.Controls 2.15
import QtQuick.Layouts 1.15
import "../../../common_qml"
import "../../../common_qml/Theme.js" as Theme

Rectangle {
    id: root
    objectName: "circulationAndStatusView"
    color: Theme.surfaceWhite

    property int currentSubTab: 0
    property var currentCheckoutStudent: null

    property alias deskView: deskView
    property alias activeLoansView: activeLoansView
    property alias finesView: finesView
    property alias subTabDesk: subTabDesk
    property alias subTabLoans: subTabLoans
    property alias subTabFines: subTabFines

    property alias studentLookupInput: deskView.studentLookupInput
    property alias btnLookupStudent: deskView.btnLookupStudent
    property alias checkoutStudentName: deskView.checkoutStudentName
    property alias barcodeInput: deskView.barcodeInput
    property alias btnCheckout: deskView.btnCheckout
    property alias btnReturn: deskView.btnReturn
    property alias deskStatusText: deskView.deskStatusText
    property alias activeLoanList: activeLoansView.activeLoanList
    property alias activeLoanModel: activeLoansView.activeLoanModel
    property alias fineList: finesView.fineList
    property alias fineModel: finesView.fineModel

    signal lookupStudentRequested()
    signal checkoutRequested()
    signal returnRequested()
    signal loadActiveLoansRequested()
    signal loadFinesRequested()

    function switchSubTab(idx) {
        currentSubTab = idx
        if (idx === 1) loadActiveLoansRequested()
        else if (idx === 2) loadFinesRequested()
    }

    component SegTabBtn: StyledButton {
        id: segBtn
        variant: StyledButton.Ghost
        property bool selected: false
        property string badgeText: ""
        implicitHeight: Math.max(36, Math.round(segContent.implicitHeight + 14))
        Layout.preferredHeight: implicitHeight

        contentItem: RowLayout {
            id: segContent
            spacing: 6
            Item { Layout.preferredWidth: 4; Layout.preferredHeight: 1 }
            Text {
                text: segBtn.text
                color: segBtn.selected ? "#ffffff" : Theme.textSecondary
                font.pixelSize: 13
                font.bold: segBtn.selected
                horizontalAlignment: Text.AlignLeft
                verticalAlignment: Text.AlignVCenter
            }
            Rectangle {
                visible: segBtn.badgeText !== ""
                radius: 9
                color: segBtn.selected ? "#1d4ed8" : Theme.borderSubtle
                implicitWidth: Math.max(20, badgeLbl.implicitWidth + 10)
                implicitHeight: Math.max(18, badgeLbl.implicitHeight + 4)
                Text {
                    id: badgeLbl
                    anchors.centerIn: parent
                    text: segBtn.badgeText
                    color: segBtn.selected ? "#ffffff" : Theme.textStrong
                    font.pixelSize: 11
                    font.bold: true
                }
            }
            Item { Layout.preferredWidth: 4; Layout.preferredHeight: 1 }
        }

        background: Rectangle {
            implicitHeight: segBtn.implicitHeight
            radius: 7
            color: segBtn.selected ? Theme.accentPrimary : (segBtn.hovered ? Theme.surfaceHover : "transparent")
            border.color: segBtn.selected ? Theme.accentPrimary : "transparent"
        }
    }

    ColumnLayout {
        anchors.fill: parent
        spacing: 0

        // Unified Header + Segmented Pill Strip
        Rectangle {
            Layout.fillWidth: true
            implicitHeight: headerCol.implicitHeight + 28
            height: implicitHeight
            color: Theme.surfaceSubtle

            ColumnLayout {
                id: headerCol
                anchors.fill: parent
                anchors.leftMargin: 24
                anchors.rightMargin: 24
                anchors.topMargin: 16
                anchors.bottomMargin: 12
                spacing: 10

                Text {
                    text: "ยืม-คืน และสถานะหนังสือ (Circulation & Book Status)"
                    font.bold: true
                    font.pixelSize: 21
                    color: Theme.textStrong
                    Layout.fillWidth: true
                    elide: Text.ElideRight
                }

                Rectangle {
                    Layout.fillWidth: true
                    implicitHeight: pillFlow.implicitHeight + 10
                    height: implicitHeight
                    radius: 10
                    color: Theme.surfaceWhite
                    border.color: Theme.borderSubtle

                    Flow {
                        id: pillFlow
                        anchors.fill: parent
                        anchors.margins: 5
                        spacing: 6

                        SegTabBtn {
                            id: subTabDesk
                            objectName: "subTabDesk"
                            text: "🔄 ยืม-คืนหนังสือ"
                            selected: root.currentSubTab === 0
                            onClicked: root.switchSubTab(0)
                        }
                        SegTabBtn {
                            id: subTabLoans
                            objectName: "subTabLoans"
                            text: "📋 กำลังยืมอยู่ / สถานะ"
                            badgeText: activeLoansView.activeLoanModel.count > 0 ? String(activeLoansView.activeLoanModel.count) : ""
                            selected: root.currentSubTab === 1
                            onClicked: root.switchSubTab(1)
                        }
                        SegTabBtn {
                            id: subTabFines
                            objectName: "subTabFines"
                            text: "💰 ค่าปรับและการชำระ"
                            badgeText: finesView.fineModel.count > 0 ? String(finesView.fineModel.count) : ""
                            selected: root.currentSubTab === 2
                            onClicked: root.switchSubTab(2)
                        }
                    }
                }
            }

            Rectangle {
                anchors.bottom: parent.bottom
                anchors.left: parent.left
                anchors.right: parent.right
                height: 1
                color: Theme.borderSubtle
            }
        }

        StackLayout {
            id: circulationSubStack
            objectName: "circulationSubStack"
            Layout.fillWidth: true
            Layout.fillHeight: true
            currentIndex: root.currentSubTab

            CirculationDeskView {
                id: deskView
                objectName: "deskView"
                showHeader: false
                currentCheckoutStudent: root.currentCheckoutStudent
                onLookupStudentRequested: root.lookupStudentRequested()
                onCheckoutRequested: root.checkoutRequested()
                onReturnRequested: root.returnRequested()
            }

            ActiveLoansView {
                id: activeLoansView
                objectName: "activeLoansView"
                showHeader: false
            }

            FinesManagementView {
                id: finesView
                objectName: "finesView"
                showHeader: false
                onLoadFinesRequested: root.loadFinesRequested()
            }
        }
    }
}
