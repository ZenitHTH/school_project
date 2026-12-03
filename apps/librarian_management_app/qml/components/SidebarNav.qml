import QtQuick 2.15
import QtQuick.Controls 2.15
import QtQuick.Layouts 1.15
import "../../../common_qml"

Rectangle {
    id: sidebarRoot
    objectName: "sidebarNavRect"
    color: "#0f172a"
    clip: true

    property int currentIndex: 0
    property real uiScale: 1.0
    property bool collapsed: false
    property int defaultExpandedWidth: 236
    property int expandedWidth: 236
    property int minExpandedWidth: 196
    property int maxExpandedWidth: 380
    property bool _resizing: false

    readonly property int collapsedRailWidth: Math.max(58, Math.round(62 * Math.max(1.0, uiScale)))
    readonly property int targetExpandedWidth: Math.max(
        260,
        Math.min(420, Math.round(expandedWidth * Math.max(1.0, uiScale)))
    )

    readonly property int currentTargetWidth: collapsed
        ? collapsedRailWidth
        : (uiScale > 1.01 ? targetExpandedWidth : Math.max(minExpandedWidth, Math.min(maxExpandedWidth, expandedWidth)))

    Layout.fillHeight: true
    Layout.preferredWidth: currentTargetWidth
    Layout.minimumWidth: currentTargetWidth
    Layout.maximumWidth: currentTargetWidth

    property alias navBtnCatalog: navBtnCatalog
    property alias navBtnGenerator: navBtnGenerator
    property alias navBtnCategories: navBtnCategories
    property alias navBtnCirculation: navBtnCirculation
    property alias navBtnSettings: navBtnSettings
    property alias navBtnLanSettings: navBtnLanSettings
    property alias navBtnDbTransfer: navBtnDbTransfer
    property alias navBtnStudentSync: navBtnStudentSync
    property alias navBtnLogs: navBtnLogs
    property alias btnToggleSidebar: btnToggleSidebar
    property alias openWizardBtn: openWizardBtn
    property alias groupBookMgmt: groupBookMgmt
    property alias groupSettings: groupSettings

    signal navigateRequested(int targetIndex)
    signal wizardRequested()

    readonly property bool bookGroupHasActive: currentIndex === 0 || currentIndex === 1 || currentIndex === 6 || currentIndex === 7
    readonly property bool settingsGroupHasActive: currentIndex === 2 || currentIndex === 3 || currentIndex === 4 || currentIndex === 5 || currentIndex === 8

    function ensureGroupForIndex(idx) {
        if (idx === 0 || idx === 1 || idx === 6 || idx === 7) groupBookMgmt.expanded = true
        else if (idx === 2 || idx === 3 || idx === 4 || idx === 5 || idx === 8) groupSettings.expanded = true
    }

    onCurrentIndexChanged: ensureGroupForIndex(currentIndex)
    onNavigateRequested: function(targetIndex) { ensureGroupForIndex(targetIndex) }

    ColumnLayout {
        anchors.fill: parent
        anchors.leftMargin: sidebarRoot.collapsed ? 6 : 10
        anchors.rightMargin: sidebarRoot.collapsed ? 8 : 12
        anchors.topMargin: 12
        anchors.bottomMargin: 12
        spacing: 6

        // Compact Brand Header + Collapse Toggle
        RowLayout {
            Layout.fillWidth: true
            spacing: 6

            RowLayout {
                visible: !sidebarRoot.collapsed
                Layout.fillWidth: true
                spacing: 8
                Rectangle {
                    width: 28
                    height: 28
                    radius: 7
                    color: "#1e293b"
                    border.color: "#334155"
                    Text {
                        anchors.centerIn: parent
                        text: "📚"
                        font.pixelSize: 15
                    }
                }
                Text {
                    text: "ห้องสมุด SMTE"
                    color: "#f8fafc"
                    font.bold: true
                    font.pixelSize: 15
                    elide: Text.ElideRight
                    clip: true
                    Layout.fillWidth: true
                }
            }

            StyledButton {
                id: btnToggleSidebar
                objectName: "btnToggleSidebar"
                variant: StyledButton.Ghost
                Layout.alignment: sidebarRoot.collapsed ? Qt.AlignHCenter : Qt.AlignRight
                Layout.fillWidth: sidebarRoot.collapsed
                implicitWidth: sidebarRoot.collapsed ? 42 : 30
                implicitHeight: 30
                Layout.preferredHeight: 30
                onClicked: sidebarRoot.collapsed = !sidebarRoot.collapsed
                ToolTip.visible: hovered
                ToolTip.delay: 250
                ToolTip.text: sidebarRoot.collapsed ? "ขยายแถบเมนูด้านซ้าย" : "ย่อแถบเมนูด้านซ้าย"
                contentItem: Text {
                    text: sidebarRoot.collapsed ? "»" : "«"
                    color: btnToggleSidebar.hovered ? "#38bdf8" : "#94a3b8"
                    font.bold: true
                    font.pixelSize: 15
                    horizontalAlignment: Text.AlignHCenter
                    verticalAlignment: Text.AlignVCenter
                }
                background: Rectangle {
                    radius: 6
                    color: btnToggleSidebar.hovered ? "#1e293b" : "transparent"
                    border.color: btnToggleSidebar.hovered ? "#334155" : "transparent"
                }
            }
        }

        Rectangle {
            Layout.fillWidth: true
            height: 1
            color: "#1e293b"
            Layout.bottomMargin: 2
        }

        ScrollView {
            id: sidebarScroll
            Layout.fillWidth: true
            Layout.fillHeight: true
            clip: true
            ScrollBar.horizontal.policy: ScrollBar.AlwaysOff

            ColumnLayout {
                width: sidebarScroll.availableWidth
                spacing: 6

                SidebarGroup {
                    id: groupBookMgmt
                    objectName: "groupBookMgmt"
                    groupIcon: "📚"
                    title: "จัดการหนังสือ"
                    expanded: true
                    collapsedRail: sidebarRoot.collapsed
                    hasActiveChild: sidebarRoot.bookGroupHasActive

                    SidebarNavItem {
                        id: navBtnCatalog
                        objectName: "navBtnCatalog"
                        iconText: "🔍"
                        labelText: "ค้นหาหนังสือ"
                        indented: true
                        collapsed: sidebarRoot.collapsed
                        active: sidebarRoot.currentIndex === 0
                        onClicked: sidebarRoot.navigateRequested(0)
                    }
                    SidebarNavItem {
                        id: navBtnGenerator
                        objectName: "navBtnGenerator"
                        iconText: "➕"
                        labelText: "เพิ่มหนังสือ / หมวดหมู่"
                        indented: true
                        collapsed: sidebarRoot.collapsed
                        active: sidebarRoot.currentIndex === 6
                        onClicked: sidebarRoot.navigateRequested(6)
                    }
                    SidebarNavItem {
                        id: navBtnCategories
                        objectName: "navBtnCategories"
                        iconText: "🏷️"
                        labelText: "บาร์โค้ดหนังสือ"
                        indented: true
                        collapsed: sidebarRoot.collapsed
                        active: sidebarRoot.currentIndex === 7
                        onClicked: sidebarRoot.navigateRequested(7)
                    }
                    SidebarNavItem {
                        id: navBtnCirculation
                        objectName: "navBtnCirculation"
                        iconText: "🔄"
                        labelText: "ยืม-คืน และสถานะ"
                        indented: true
                        collapsed: sidebarRoot.collapsed
                        active: sidebarRoot.currentIndex === 1
                        onClicked: sidebarRoot.navigateRequested(1)
                    }
                }

                SidebarGroup {
                    id: groupSettings
                    objectName: "groupSettings"
                    groupIcon: "⚙️"
                    title: "ตั้งค่าระบบ"
                    expanded: true
                    collapsedRail: sidebarRoot.collapsed
                    hasActiveChild: sidebarRoot.settingsGroupHasActive
                    showTopDivider: true

                    SidebarNavItem {
                        id: navBtnSettings
                        objectName: "navBtnSettings"
                        iconText: "🎨"
                        labelText: "ตั้งค่าฟอนต์และขนาด"
                        indented: true
                        collapsed: sidebarRoot.collapsed
                        active: sidebarRoot.currentIndex === 8
                        onClicked: sidebarRoot.navigateRequested(8)
                    }
                    SidebarNavItem {
                        id: navBtnLanSettings
                        objectName: "navBtnLanSettings"
                        iconText: "🌐"
                        labelText: "ตั้งค่าเซิร์ฟเวอร์ (LAN)"
                        indented: true
                        collapsed: sidebarRoot.collapsed
                        active: sidebarRoot.currentIndex === 2
                        onClicked: sidebarRoot.navigateRequested(2)
                    }
                    SidebarNavItem {
                        id: navBtnDbTransfer
                        objectName: "navBtnDbTransfer"
                        iconText: "💾"
                        labelText: "ส่งออก / นำเข้าฐานข้อมูล"
                        indented: true
                        collapsed: sidebarRoot.collapsed
                        active: sidebarRoot.currentIndex === 4
                        onClicked: sidebarRoot.navigateRequested(4)
                    }
                    SidebarNavItem {
                        id: navBtnStudentSync
                        objectName: "navBtnStudentSync"
                        iconText: "👥"
                        labelText: "ส่งออก / นำเข้า / ซิงค์นักเรียน"
                        indented: true
                        collapsed: sidebarRoot.collapsed
                        active: sidebarRoot.currentIndex === 3
                        onClicked: sidebarRoot.navigateRequested(3)
                    }
                    SidebarNavItem {
                        id: navBtnLogs
                        objectName: "navBtnLogs"
                        iconText: "📜"
                        labelText: "ประวัติกิจกรรม (Log)"
                        indented: true
                        collapsed: sidebarRoot.collapsed
                        active: sidebarRoot.currentIndex === 5
                        onClicked: sidebarRoot.navigateRequested(5)
                    }
                }
            }
        }

        Rectangle {
            Layout.fillWidth: true
            height: 1
            color: "#1e293b"
        }

        SidebarNavItem {
            id: openWizardBtn
            objectName: "openWizardBtn"
            iconText: "🛠️"
            labelText: "ตัวช่วยสร้างฐานข้อมูล"
            collapsed: sidebarRoot.collapsed
            onClicked: sidebarRoot.wizardRequested()
        }

        RowLayout {
            Layout.fillWidth: true
            Layout.leftMargin: sidebarRoot.collapsed ? 0 : 8
            spacing: 6
            Item { Layout.fillWidth: sidebarRoot.collapsed; Layout.preferredHeight: 1 }
            Rectangle {
                width: 8
                height: 8
                radius: 4
                color: "#22c55e"
                Layout.alignment: Qt.AlignVCenter
                Layout.fillWidth: false
            }
            Item { Layout.fillWidth: sidebarRoot.collapsed; Layout.preferredHeight: 1 }
            Text {
                visible: !sidebarRoot.collapsed
                text: "ฐานข้อมูลพร้อมใช้งาน"
                color: "#94a3b8"
                font.pixelSize: 11
                elide: Text.ElideRight
                Layout.fillWidth: true
            }
        }
    }

    // Drag-to-resize handle on right edge (double-click resets width)
    Rectangle {
        id: resizeHandle
        objectName: "sidebarResizeHandle"
        visible: !sidebarRoot.collapsed
        anchors.top: parent.top
        anchors.bottom: parent.bottom
        anchors.right: parent.right
        width: 5
        color: (resizeMouse.containsMouse || resizeMouse.pressed) ? "#38bdf8" : "#1e293b"

        MouseArea {
            id: resizeMouse
            anchors.fill: parent
            anchors.leftMargin: -2
            anchors.rightMargin: -2
            hoverEnabled: true
            cursorShape: Qt.SplitHCursor
            property real pressSceneX: 0
            property int startWidth: 236

            onPressed: function(mouse) {
                sidebarRoot._resizing = true
                pressSceneX = mapToItem(null, mouse.x, mouse.y).x
                startWidth = sidebarRoot.expandedWidth
            }
            onPositionChanged: function(mouse) {
                if (!pressed) return
                var curSceneX = mapToItem(null, mouse.x, mouse.y).x
                var delta = Math.round((curSceneX - pressSceneX) / Math.max(1.0, sidebarRoot.uiScale))
                var nextW = Math.max(sidebarRoot.minExpandedWidth, Math.min(sidebarRoot.maxExpandedWidth, startWidth + delta))
                sidebarRoot.expandedWidth = nextW
            }
            onReleased: sidebarRoot._resizing = false
            onCanceled: sidebarRoot._resizing = false
            onDoubleClicked: sidebarRoot.expandedWidth = sidebarRoot.defaultExpandedWidth
        }
    }
}
