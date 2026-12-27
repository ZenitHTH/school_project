import QtQuick 2.15
import QtQuick.Controls 2.15
import QtQuick.Layouts 1.15
import "../../../common_qml"
import "../../../common_qml/AdapterHelper.js" as AdapterHelper
import "../../../common_qml/Typography.js" as Typography

Item {
    id: root
    objectName: "bookDialogs"
    anchors.fill: parent

    property var rootWindow: null
    property var dialogDuplicateBook: null
    property bool _awaitingDialogIsbnFetch: false
    property string _dialogActiveFetchIsbn: ""
    property string _dialogLastAutofilledIsbn: ""
    property bool _dialogTitleAutofilled: false
    property bool _dialogAuthorAutofilled: false
    property bool _dialogApplyingAutofill: false
    property bool _preserveOnReopen: false

    property alias addBookDialog: addBookDialog
    property alias newBookTitle: newBookTitle
    property alias newBookIsbn: newBookIsbn
    property alias btnDialogFetchIsbn: btnDialogFetchIsbn
    property alias chkDialogAutoFetchIsbn: chkDialogAutoFetchIsbn
    property alias newBookAuthor: newBookAuthor
    property alias newBookBarcodes: newBookBarcodes
    property alias addBookStatusText: addBookStatusText

    property alias addCopiesDialog: addCopiesDialog
    property alias addCopiesCountInput: addCopiesCountInput
    property alias btnSubmitAddCopies: btnSubmitAddCopies

    property alias barcodeConfirmDialog: barcodeConfirmDialog
    property alias barcodeConfirmList: barcodeConfirmList
    property alias barcodeConfirmModel: barcodeConfirmModel
    property alias pdfExportStatusText: pdfExportStatusText

    property alias editBookDialog: editBookDialog
    property alias editBookTitleInput: editBookDialog.editBookTitleInput
    property alias editBookAuthorInput: editBookDialog.editBookAuthorInput
    property alias editBookIsbnInput: editBookDialog.editBookIsbnInput
    property alias editBookCategoryCombo: editBookDialog.editBookCategoryCombo
    property alias editBookCategoryModel: editBookDialog.editBookCategoryModel
    property alias editBookShelfInput: editBookDialog.editBookShelfInput
    property alias editBookCopiesInput: editBookDialog.editBookCopiesInput
    property alias editBookStatusText: editBookDialog.editBookStatusText

    property alias deleteBookDialog: deleteBookDialog
    property alias deleteBookConfirmText: deleteBookConfirmText
    property alias btnConfirmDeleteBook: btnConfirmDeleteBook

    function openAddCopiesDialog(bookId, title) {
        if (rootWindow) {
            rootWindow.selectedBookId = bookId
            rootWindow.selectedBookTitle = title
        }
        addCopiesCountInput.text = "1"
        addCopiesDialog.isSubmitting = false
        addCopiesDialog.open()
    }

    function openEditBookDialog(bookId, title, author, isbn, categoryId, shelf, totalCopies) {
        editBookDialog.targetBookId = bookId
        editBookTitleInput.text = title
        editBookAuthorInput.text = author
        editBookIsbnInput.text = isbn
        editBookDialog.chkNoIsbnEdit.checked = (isbn === "")
        editBookShelfInput.text = shelf
        editBookStatusText.text = ""
        var copies = (typeof totalCopies === "number" && totalCopies > 0) ? totalCopies : (parseInt(totalCopies) || 1)
        editBookDialog.currentTotalCopies = copies
        editBookCopiesInput.text = copies.toString()

        editBookCategoryModel.clear()
        editBookCategoryModel.append({ "category_id": 0, "name": "-- ไม่ระบุหมวดหมู่ --" })
        var selectedIndex = 0
        var cats = AdapterHelper.safeParseJson(librarianAdmin.getCategories(), [], "BookActionDialogs.openEditBookDialog")
        for (var i = 0; i < cats.length; i++) {
            editBookCategoryModel.append(cats[i])
            if (cats[i].category_id === categoryId) selectedIndex = i + 1
        }
        editBookCategoryCombo.currentIndex = selectedIndex
        editBookDialog.loadCopiesBreakdown(bookId)
        editBookDialog.open()
    }

    function submitEditBook() {
        var title = editBookTitleInput.text.trim()
        if (!title) {
            editBookStatusText.text = "✗ กรุณาระบุชื่อหนังสือ"
            return
        }
        var catId = ""
        if (editBookCategoryCombo.currentIndex > 0) {
            catId = editBookCategoryModel.get(editBookCategoryCombo.currentIndex).category_id.toString()
        }
        var res = JSON.parse(librarianAdmin.updateBook(
            editBookDialog.targetBookId,
            title,
            editBookDialog.chkNoIsbnEdit.checked ? "" : editBookIsbnInput.text.trim(),
            editBookAuthorInput.text.trim(),
            catId,
            editBookShelfInput.text.trim()
        ))
        if (!res.ok) {
            editBookStatusText.text = "✗ " + (res.error || "แก้ไขไม่สำเร็จ")
            return
        }

        var newTotal = parseInt(editBookCopiesInput.text) || editBookDialog.currentTotalCopies
        if (newTotal !== editBookDialog.currentTotalCopies) {
            var copyRes = JSON.parse(librarianAdmin.adjustBookCopies(editBookDialog.targetBookId, newTotal))
            if (!copyRes.ok) {
                editBookStatusText.text = "✗ " + (copyRes.error || "ปรับปรุงจำนวนเล่มไม่สำเร็จ")
                return
            }
        }

        editBookDialog.close()
        if (rootWindow) {
            rootWindow.searchBooks()
            rootWindow.loadBooksForExistingSelector()
            if (rootWindow._printableBooksLoaded && typeof rootWindow.loadPrintableBooks === "function") {
                rootWindow.loadPrintableBooks("")
            }
        }
    }

    function openDeleteBookDialog(bookId, title) {
        deleteBookDialog.targetBookId = bookId
        deleteBookDialog.targetBookTitle = title
        deleteBookConfirmText.text = "ต้องการลบหนังสือ '" + title + "' หรือไม่?"
        deleteBookDialog.open()
    }

    function executeDeleteBook() {
        var res = JSON.parse(librarianAdmin.deleteBook(deleteBookDialog.targetBookId))
        if (res.ok) {
            deleteBookDialog.close()
            if (rootWindow) {
                rootWindow.searchBooks()
                rootWindow.loadBooksForExistingSelector()
                if (rootWindow._printableBooksLoaded && typeof rootWindow.loadPrintableBooks === "function") {
                    rootWindow.loadPrintableBooks("")
                }
            }
        } else {
            deleteBookConfirmText.text = "✗ " + (res.error || "ลบหนังสือไม่สำเร็จ")
        }
    }

    function isArabicIsbn(input) {
        if (!input || !input.trim()) return false
        var clean = input.replace(/[-\s]/g, "")
        if (!clean) return false
        return /^[0-9]+$/.test(clean) || (/^[0-9]{9}[xX]$/.test(clean))
    }

    function checkDialogIsbnDuplicate(rawIsbn) {
        if (!rawIsbn || !rawIsbn.trim() || !root.isArabicIsbn(rawIsbn)) {
            dialogDuplicateBook = null
            if (addBookStatusText.text.indexOf("⚠️") !== -1) addBookStatusText.text = ""
            return
        }
        var res = AdapterHelper.safeParseJson(librarianAdmin.checkBookByIsbn(rawIsbn.trim()), null, "BookActionDialogs.checkDialogIsbnDuplicate")
        if (res && res.ok && res.exists && res.book) {
            dialogDuplicateBook = res.book
            addBookStatusText.text = "⚠️ หนังสือนี้มีอยู่ในระบบแล้ว: '" + res.book.title + "'"
        } else {
            dialogDuplicateBook = null
            if (addBookStatusText.text.indexOf("⚠️") !== -1) addBookStatusText.text = ""
        }
    }

    function _normalizeIsbn(input) {
        return (input || "").replace(/[-\s]/g, "").toUpperCase()
    }

    function applyDialogAutofill(data, normIsbn) {
        _dialogApplyingAutofill = true
        if (data.title) {
            newBookTitle.text = data.title
            _dialogTitleAutofilled = true
        }
        if (data.author !== undefined) {
            newBookAuthor.text = data.author
            _dialogAuthorAutofilled = true
        }
        _dialogLastAutofilledIsbn = normIsbn || _normalizeIsbn(newBookIsbn.text)
        _dialogApplyingAutofill = false
        if (!dialogDuplicateBook) {
            addBookStatusText.text = "✓ ดึงข้อมูลสำเร็จ"
        }
    }

    function fetchDialogIsbnAndAutofill() {
        if (dialogIsbnAutoFetchTimer.running) dialogIsbnAutoFetchTimer.stop()
        if (dialogDuplicateBook !== null) return
        var rawIsbn = newBookIsbn.text.trim()
        if (!rawIsbn) {
            addBookStatusText.text = "✗ cannot fetch data"
            return
        }
        if (!isArabicIsbn(rawIsbn)) {
            addBookStatusText.text = "✗ ลืมเปลี่ยนภาษา"
            return
        }
        executeDialogFetch(rawIsbn)
    }

    function _handleDialogIsbnResult(payload) {
        var curIsbn = _normalizeIsbn(newBookIsbn.text)
        var res = null
        try {
            res = JSON.parse(payload)
        } catch (e) {
            if (!_dialogActiveFetchIsbn || _dialogActiveFetchIsbn === curIsbn) {
                addBookStatusText.text = "✗ cannot fetch data"
                _awaitingDialogIsbnFetch = false
                _dialogActiveFetchIsbn = ""
                btnDialogFetchIsbn.enabled = true
            }
            return
        }
        var respIsbn = _normalizeIsbn((res && res.isbn) ? res.isbn : ((res && res.data && res.data.isbn) ? res.data.isbn : ""))
        if (respIsbn && respIsbn !== curIsbn) {
            if (!_dialogActiveFetchIsbn || _dialogActiveFetchIsbn !== curIsbn) {
                _awaitingDialogIsbnFetch = false
                btnDialogFetchIsbn.enabled = true
            }
            return
        }
        try {
            if (res.ok && res.data) {
                applyDialogAutofill(res.data, respIsbn || curIsbn)
            } else {
                addBookStatusText.text = res.error === "ลืมเปลี่ยนภาษา" ? "✗ ลืมเปลี่ยนภาษา" : "✗ cannot fetch data"
            }
        } finally {
            _awaitingDialogIsbnFetch = false
            _dialogActiveFetchIsbn = ""
            btnDialogFetchIsbn.enabled = true
        }
    }

    Connections {
        target: (typeof librarianAdmin !== "undefined" && librarianAdmin) ? librarianAdmin : null
        function onIsbnLookupCompleted(payload) {
            if (root._awaitingDialogIsbnFetch) {
                root._handleDialogIsbnResult(payload)
            }
        }
    }

    function executeDialogFetch(rawIsbn) {
        _dialogActiveFetchIsbn = _normalizeIsbn(rawIsbn)
        _awaitingDialogIsbnFetch = true
        btnDialogFetchIsbn.enabled = false
        addBookStatusText.text = "กำลังค้นหา..."
        librarianAdmin.fetchIsbnMetadataAsync(rawIsbn)
    }

    Timer {
        id: dialogIsbnAutoFetchTimer
        interval: 300
        repeat: false
        onTriggered: {
            if (chkDialogAutoFetchIsbn.checked && root.dialogDuplicateBook === null) {
                root.fetchDialogIsbnAndAutofill()
            }
        }
    }

    Component.onDestruction: {
        if (dialogIsbnAutoFetchTimer.running) {
            dialogIsbnAutoFetchTimer.stop()
        }
    }

    // 1. Add Book Dialog
    StyledDialog {
        id: addBookDialog
        objectName: "addBookDialog"
        title: "เพิ่มหนังสือใหม่และสร้างบาร์โค้ด"
        standardButtons: Dialog.Ok | Dialog.Cancel
        width: Math.min(480, rootWindow ? rootWindow.width - 40 : 450)
        onAboutToShow: {
            if (root._preserveOnReopen) {
                root._preserveOnReopen = false
                return
            }
            root._awaitingDialogIsbnFetch = false
            root._dialogActiveFetchIsbn = ""
            root._dialogLastAutofilledIsbn = ""
            root._dialogTitleAutofilled = false
            root._dialogAuthorAutofilled = false
            btnDialogFetchIsbn.enabled = true
            dialogDuplicateBook = null
            addBookStatusText.text = ""
            root._dialogApplyingAutofill = true
            newBookTitle.text = ""
            newBookAuthor.text = ""
            newBookIsbn.text = ""
            root._dialogApplyingAutofill = false
            newBookBarcodes.text = "1"
            chkNoIsbn.checked = false
        }

        ColumnLayout {
            anchors.fill: parent
            spacing: 8
            StyledTextInput {
                id: newBookTitle
                objectName: "newBookTitle"
                placeholderText: "ชื่อหนังสือ"
                Layout.fillWidth: true
                onTextChanged: {
                    if (!root._dialogApplyingAutofill) {
                        root._dialogTitleAutofilled = false
                    }
                }
            }
            RowLayout {
                Layout.fillWidth: true
                spacing: 8
                StyledTextInput {
                    id: newBookIsbn
                    objectName: "newBookIsbn"
                    placeholderText: "ISBN (บาร์โค้ดจากสำนักพิมพ์)"
                    enabled: !chkNoIsbn.checked
                    Layout.fillWidth: true
                    onAccepted: {
                        root.checkDialogIsbnDuplicate(text)
                        if (chkDialogAutoFetchIsbn.checked && root.dialogDuplicateBook === null) {
                            root.fetchDialogIsbnAndAutofill()
                        }
                    }
                    onTextChanged: {
                        if (chkNoIsbn.checked) {
                            if (addBookStatusText.text === "✗ ลืมเปลี่ยนภาษา")
                                addBookStatusText.text = ""
                            return
                        }
                        if (text.trim() !== "" && !root.isArabicIsbn(text)) {
                            addBookStatusText.text = "✗ ลืมเปลี่ยนภาษา"
                            return
                        }
                        if (addBookStatusText.text === "✗ ลืมเปลี่ยนภาษา") {
                            addBookStatusText.text = ""
                        }
                        var clean = text.replace(/[-\s]/g, "")
                        var curNorm = root._normalizeIsbn(text)
                        if (root._dialogLastAutofilledIsbn !== "" && curNorm !== root._dialogLastAutofilledIsbn) {
                            root._dialogApplyingAutofill = true
                            if (root._dialogTitleAutofilled) newBookTitle.text = ""
                            if (root._dialogAuthorAutofilled) newBookAuthor.text = ""
                            root._dialogTitleAutofilled = false
                            root._dialogAuthorAutofilled = false
                            root._dialogLastAutofilledIsbn = ""
                            root._dialogApplyingAutofill = false
                            root.dialogDuplicateBook = null
                        }
                        if (clean.length >= 10) {
                            root.checkDialogIsbnDuplicate(text)
                        } else if (clean.length < 10 && addBookStatusText.text.indexOf("⚠️") !== -1) {
                            addBookStatusText.text = ""
                        }
                        if (chkDialogAutoFetchIsbn.checked && clean.length === 13) {
                            dialogIsbnAutoFetchTimer.restart()
                        }
                    }
                }
                StyledButton {
                    variant: StyledButton.Neutral
                    id: btnDialogFetchIsbn
                    objectName: "btnDialogFetchIsbn"
                    text: "🔍 ดึงข้อมูล"
                    implicitHeight: Math.max(36, Math.round(contentItem.implicitHeight + 12))
                    onClicked: root.fetchDialogIsbnAndAutofill()
                }
                CheckBox {
                    id: chkNoIsbn
                    objectName: "chkNoIsbnAdd"
                    text: "ไม่มี ISBN (No ISBN)"
                    font.pixelSize: 12
                    onCheckedChanged: {
                        if (checked)
                            newBookIsbn.text = "-"
                        else if (newBookIsbn.text === "-")
                            newBookIsbn.text = ""
                    }
                }
            }
            CheckBox {
                id: chkDialogAutoFetchIsbn
                objectName: "chkDialogAutoFetchIsbn"
                text: "ค้นหาอัตโนมัติเมื่อสแกน (Auto-fetch on scan)"
                checked: true
                font.pixelSize: 12
            }
            StyledTextInput {
                id: newBookAuthor
                objectName: "newBookAuthor"
                placeholderText: "ผู้แต่ง"
                Layout.fillWidth: true
                onTextChanged: {
                    if (!root._dialogApplyingAutofill) {
                        root._dialogAuthorAutofilled = false
                    }
                }
            }
            StyledTextInput {
                id: newBookBarcodes
                objectName: "newBookBarcodes"
                placeholderText: "จำนวนเล่ม (เช่น 2) หรือระบุบาร์โค้ดคั่นด้วยจุลภาค"
                text: "1"
                Layout.fillWidth: true
            }
            RowLayout {
                Layout.fillWidth: true
                spacing: 8
                visible: root._awaitingDialogIsbnFetch || addBookStatusText.text !== ""
                BusyIndicator {
                    id: dialogIsbnBusyIndicator
                    objectName: "dialogIsbnBusyIndicator"
                    running: root._awaitingDialogIsbnFetch
                    visible: running
                    Layout.preferredWidth: 20
                    Layout.preferredHeight: 20
                }
                Text {
                    id: addBookStatusText
                    objectName: "addBookStatusText"
                    visible: text !== ""
                    color: text.startsWith("✓") ? "#16a34a" : (text.startsWith("⚠️") ? "#d97706" : "#dc2626")
                    font.pixelSize: 12
                    wrapMode: Text.Wrap
                    Layout.fillWidth: true
                }
            }
        }

        onAccepted: {
            if (!newBookTitle.text.trim()) return
            var res = JSON.parse(librarianAdmin.addBook(newBookTitle.text, chkNoIsbn.checked ? "" : newBookIsbn.text, newBookAuthor.text, "", "", "", newBookBarcodes.text))
            if (res.ok) {
                if (res.data && res.data.barcodes && res.data.barcodes.length > 0) {
                    barcodeConfirmModel.clear()
                    if (rootWindow) rootWindow.lastGeneratedBarcodes = res.data.barcodes
                    for (var i = 0; i < res.data.barcodes.length; i++) {
                        barcodeConfirmModel.append({ "barcode": res.data.barcodes[i] })
                    }
                    pdfExportStatusText.text = ""
                    barcodeConfirmDialog.open()
                }
                newBookTitle.text = ""
                newBookAuthor.text = ""
                newBookIsbn.text = ""
                newBookBarcodes.text = "1"
                addBookStatusText.text = ""
                dialogDuplicateBook = null
                if (rootWindow) {
                    rootWindow.searchBooks()
                    rootWindow.loadBooksForExistingSelector()
                    if (rootWindow._printableBooksLoaded && typeof rootWindow.loadPrintableBooks === "function") {
                        rootWindow.loadPrintableBooks("")
                    }
                }
            } else {
                addBookStatusText.text = "✗ " + (res.error || "บันทึกหนังสือไม่สำเร็จ")
                root._preserveOnReopen = true
                addBookDialog.open()
            }
        }
    }

    // 2. Add Copies Dialog
    StyledDialog {
        id: addCopiesDialog
        objectName: "addCopiesDialog"
        title: "➕ เพิ่มเล่มหนังสือ: " + (rootWindow ? rootWindow.selectedBookTitle : "")
        standardButtons: Dialog.NoButton
        width: Math.min(460, rootWindow ? rootWindow.width - 40 : 430)

        property bool isSubmitting: false

        onAboutToShow: {
            isSubmitting = false
        }

        function executeAddCopies() {
            if (isSubmitting || !visible) {
                return
            }
            isSubmitting = true
            var succeeded = false
            try {
                var raw = addCopiesCountInput.text.trim() || "1"
                var bookId = rootWindow ? rootWindow.selectedBookId : 0
                var res = JSON.parse(librarianAdmin.addCopies(bookId, raw))
                if (res.ok && res.data && res.data.barcodes && res.data.barcodes.length > 0) {
                    succeeded = true
                    addCopiesDialog.close()
                    barcodeConfirmModel.clear()
                    if (rootWindow) rootWindow.lastGeneratedBarcodes = res.data.barcodes
                    for (var i = 0; i < res.data.barcodes.length; i++) {
                        barcodeConfirmModel.append({ "barcode": res.data.barcodes[i] })
                    }
                    pdfExportStatusText.text = ""
                    barcodeConfirmDialog.open()
                }
                if (rootWindow) {
                    rootWindow.searchBooks()
                    rootWindow.loadBooksForExistingSelector()
                    if (rootWindow._printableBooksLoaded && typeof rootWindow.loadPrintableBooks === "function") {
                        rootWindow.loadPrintableBooks("")
                    }
                }
            } finally {
                if (!succeeded) {
                    isSubmitting = false
                }
            }
        }

        ColumnLayout {
            anchors.fill: parent
            spacing: 12

            Text { text: "ระบุจำนวนเล่มที่ต้องการสร้างบาร์โค้ดเพิ่ม:"; color: "#475569"; font.pixelSize: 13 }
            RowLayout {
                Layout.fillWidth: true
                spacing: 8
                StyledTextInput {
                    id: addCopiesCountInput
                    objectName: "addCopiesCountInput"
                    placeholderText: "เช่น 4 หรือระบุบาร์โค้ดคั่นด้วยจุลภาค"
                    text: "1"
                    Layout.fillWidth: true
                    selectByMouse: true
                    enabled: !addCopiesDialog.isSubmitting
                    onAccepted: addCopiesDialog.executeAddCopies()
                }
                StyledButton {
                    variant: StyledButton.Neutral
                    text: "+1"
                    Layout.preferredWidth: 44
                    implicitHeight: Math.max(36, Math.round(contentItem.implicitHeight + 12))
                    enabled: !addCopiesDialog.isSubmitting
                    onClicked: { var c = Math.min(99, (parseInt(addCopiesCountInput.text) || 1) + 1); addCopiesCountInput.text = c.toString(); }
                }
                StyledButton {
                    variant: StyledButton.Neutral
                    text: "+4"
                    Layout.preferredWidth: 44
                    implicitHeight: Math.max(36, Math.round(contentItem.implicitHeight + 12))
                    enabled: !addCopiesDialog.isSubmitting
                    onClicked: {
                        var cur = parseInt(addCopiesCountInput.text) || 1
                        var c = Math.min(99, cur + 4)
                        addCopiesCountInput.text = c.toString()
                    }
                }
            }

            RowLayout {
                Layout.fillWidth: true
                Item { Layout.fillWidth: true }
                StyledButton {
                    variant: StyledButton.Neutral
                    text: "ยกเลิก"
                    enabled: !addCopiesDialog.isSubmitting
                    onClicked: addCopiesDialog.close()
                }
                StyledButton {
                    variant: StyledButton.Primary
                    id: btnSubmitAddCopies
                    objectName: "btnSubmitAddCopies"
                    text: "💾 เพิ่มเล่มและสร้างบาร์โค้ด"
                    highlighted: true
                    enabled: !addCopiesDialog.isSubmitting
                    onClicked: addCopiesDialog.executeAddCopies()
                }
            }
        }
    }

    // 3. Barcode Confirm Dialog
    StyledDialog {
        id: barcodeConfirmDialog
        objectName: "barcodeConfirmDialog"
        title: "สร้างบาร์โค้ดประจำเล่มสำเร็จ"
        standardButtons: Dialog.Close
        width: Math.min(460, rootWindow ? rootWindow.width - 40 : 440)

        ColumnLayout {
            anchors.fill: parent
            spacing: 12
            Text {
                text: "ระบบสร้างบาร์โค้ดประจำเล่มเรียบร้อยแล้ว (" + barcodeConfirmModel.count + " เล่ม):"
                font.bold: true
            }
            ListView {
                id: barcodeConfirmList
                Layout.fillWidth: true
                Layout.preferredHeight: Math.min(200, Math.max(60, barcodeConfirmList.contentHeight))
                clip: true
                model: ListModel { id: barcodeConfirmModel }
                delegate: Rectangle {
                    id: barcodeConfirmDelegate
                    width: barcodeConfirmList.width
                    implicitHeight: Math.max(30, Math.round(row.implicitHeight + 10))
                    height: implicitHeight
                    clip: true
                    color: index % 2 === 0 ? "#f8fafc" : "#ffffff"
                    border.color: "#e2e8f0"
                    Component.onCompleted: Typography.applyToItem(this)
                    RowLayout {
                        id: row
                        anchors.fill: parent
                        anchors.margins: 6
                        Text {
                            text: "• เล่มที่ " + (index + 1) + ": "
                            font.bold: true
                            font.pixelSize: Math.max(10, Math.round(12 * (typeof window !== "undefined" && window.fontScale ? window.fontScale : 1.0)))
                        }
                        Text {
                            text: model.barcode
                            font.family: "monospace"
                            font.pixelSize: Math.max(10, Math.round(12 * (typeof window !== "undefined" && window.fontScale ? window.fontScale : 1.0)))
                            color: "#0f766e"
                            Layout.fillWidth: true
                            elide: Text.ElideRight
                        }
                    }
                }
            }
            StyledButton {
                variant: StyledButton.Primary
                text: "📄 ส่งออกสติกเกอร์บาร์โค้ด (PDF A4)"
                highlighted: true
                Layout.alignment: Qt.AlignRight
                onClicked: {
                    var barcodes = (rootWindow && rootWindow.lastGeneratedBarcodes) ? rootWindow.lastGeneratedBarcodes : []
                    var res = JSON.parse(librarianAdmin.exportLabelsPdf(JSON.stringify(barcodes), ""))
                    if (res.ok) {
                        pdfExportStatusText.text = "✓ บันทึกไฟล์ PDF สำเร็จที่: " + res.data.output_path
                    } else {
                        pdfExportStatusText.text = "✗ ข้อผิดพลาด: " + res.error
                    }
                }
            }
            Text {
                id: pdfExportStatusText
                color: "#059669"
                font.pixelSize: 12
                wrapMode: Text.Wrap
                Layout.fillWidth: true
            }
        }
    }

    // 4. Edit Book Dialog (Modular Component)
    EditBookDialog {
        id: editBookDialog
        rootWindow: root.rootWindow
        onSaved: submitEditBook()
    }

    // 5. Delete Book Confirm Dialog
    StyledDialog {
        id: deleteBookDialog
        objectName: "deleteBookDialog"
        title: "🗑️ ยืนยันการลบหนังสือ"
        width: Math.min(420, rootWindow ? rootWindow.width - 40 : 400)
        standardButtons: Dialog.NoButton
        property int targetBookId: 0
        property string targetBookTitle: ""

        ColumnLayout {
            anchors.fill: parent
            spacing: 16

            Text {
                id: deleteBookConfirmText
                objectName: "deleteBookConfirmText"
                text: "ต้องการลบหนังสือนี้หรือไม่?"
                font.pixelSize: 13
                color: "#1e293b"
                wrapMode: Text.WordWrap
                Layout.fillWidth: true
            }

            Text {
                text: "⚠️ การลบจะปิดใช้งานหนังสือและบาร์โค้ดทั้งหมดของเล่มนี้"
                font.pixelSize: 12
                color: "#b45309"
                wrapMode: Text.WordWrap
                Layout.fillWidth: true
            }

            RowLayout {
                Layout.fillWidth: true
                Item { Layout.fillWidth: true }
                StyledButton { variant: StyledButton.Neutral; text: "ยกเลิก"; onClicked: deleteBookDialog.close() }
                StyledButton {
                    variant: StyledButton.Danger
                    id: btnConfirmDeleteBook
                    objectName: "btnConfirmDeleteBook"
                    text: "ยืนยันการลบ"
                    onClicked: executeDeleteBook()
                }
            }
        }
    }
}
