import QtQuick 2.15
import QtQuick.Controls 2.15
import QtQuick.Layouts 1.15
import QtQuick.Dialogs
import "../../common_qml"
import "components"
import "views"
import "dialogs"

ApplicationWindow {
    id: window
    visible: true
    width: 1200
    height: 800
    minimumWidth: 900
    minimumHeight: 600
    title: "ระบบจัดการห้องสมุด (Librarian Management)"
    color: "#f8fafc"

    // Force light palette so TextFields/ComboBoxes always show dark text
    // regardless of system dark mode (Fusion style inherits system palette)
    palette.window: "#f8fafc"
    palette.windowText: "#1e293b"
    palette.base: "#ffffff"
    palette.text: "#1e293b"
    palette.button: "#e2e8f0"
    palette.buttonText: "#1e293b"
    palette.highlight: "#2563eb"
    palette.highlightedText: "#ffffff"
    palette.placeholderText: "#94a3b8"

    property var currentCheckoutStudent: null
    property var lastGeneratedBarcodes: []
    property int selectedBookId: 0
    property string selectedBookTitle: ""
    property bool _printableBooksLoaded: false

    // Reactive typography properties for views and delegates
    property real fontScale: (typeof settingsView !== "undefined" && settingsView && settingsView.currentUiScale) ? (settingsView.currentFontSize / 14.0) * settingsView.currentUiScale : 1.0
    property string appFontFamily: (typeof settingsView !== "undefined" && settingsView) ? settingsView.activeFontFamily : ""
    property int appFontSize: (typeof settingsView !== "undefined" && settingsView) ? settingsView.currentFontSize : 14

    // View property aliases for script and test discovery
    property alias catalogSearchInput: catalogView.catalogSearchInput
    property alias btnSearchBooks: catalogView.btnSearchBooks
    property alias catalogList: catalogView.catalogList
    property alias catalogModel: catalogView.catalogModel
    property alias catalogCategoryCombo: catalogView.catalogCategoryCombo
    property alias catalogCategoryModel: catalogView.catalogCategoryModel
    property alias btnOpenGeneratorPage: catalogView.btnOpenGeneratorPage
    property alias btnOpenPrintPage: catalogView.btnOpenPrintPage
    property alias chulabookResultsModel: catalogView.chulabookResultsModel

    property alias studentLookupInput: circulationView.studentLookupInput
    property alias btnLookupStudent: circulationView.btnLookupStudent
    property alias checkoutStudentName: circulationView.checkoutStudentName
    property alias barcodeInput: circulationView.barcodeInput
    property alias btnCheckout: circulationView.btnCheckout
    property alias btnReturn: circulationView.btnReturn
    property alias deskStatusText: circulationView.deskStatusText

    property alias activeLoanList: circulationView.activeLoanList
    property alias activeLoanModel: circulationView.activeLoanModel

    property alias snapshotPathInput: syncView.snapshotPathInput
    property alias btnPreviewDiff: syncView.btnPreviewDiff
    property alias applySyncBtn: syncView.applySyncBtn
    property alias diffSummaryText: syncView.diffSummaryText
    property alias diffDetailsList: syncView.diffDetailsList
    property alias diffModel: syncView.diffModel

    property alias fineList: circulationView.fineList
    property alias fineModel: circulationView.fineModel

    property alias logList: auditLogView.logList
    property alias logModel: auditLogView.logModel

    property alias barcodeGenScreen: barcodeGenView
    property alias btnModeNewBook: barcodeGenView.btnModeNewBook
    property alias btnModeAddCopies: barcodeGenView.btnModeAddCopies
    property alias genBookTitle: barcodeGenView.genBookTitle
    property alias genBookAuthor: barcodeGenView.genBookAuthor
    property alias genBookIsbn: barcodeGenView.genBookIsbn
    property alias genCategoryCombo: barcodeGenView.genCategoryCombo
    property alias genCategoryModel: barcodeGenView.genCategoryModel
    property alias genShelfLocation: barcodeGenView.genShelfLocation
    property alias genExistingBookCombo: barcodeGenView.genExistingBookCombo
    property alias genExistingBooksModel: barcodeGenView.genExistingBooksModel
    property alias genCopyCountInput: barcodeGenView.genCopyCountInput
    property alias btnRefreshPreview: barcodeGenView.btnRefreshPreview
    property alias btnExecuteGenerate: barcodeGenView.btnExecuteGenerate
    property alias genStatusMessage: barcodeGenView.genStatusMessage
    property alias incomingBookPreviewCard: barcodeGenView.incomingBookPreviewCard
    property alias incomingTitleText: barcodeGenView.incomingTitleText
    property alias incomingMetaText: barcodeGenView.incomingMetaText
    property alias incomingLocationText: barcodeGenView.incomingLocationText
    property alias incomingCopyCountText: barcodeGenView.incomingCopyCountText
    property alias incomingBarcodePreviewText: barcodeGenView.incomingBarcodePreviewText
    property alias incomingBarcodesModel: barcodeGenView.incomingBarcodesModel
    property alias inventorySearchInput: barcodeGenView.inventorySearchInput
    property alias inventoryBooksList: barcodeGenView.inventoryBooksList
    property alias inventoryBooksModel: barcodeGenView.inventoryBooksModel
    property alias btnGoToPrintPage: barcodeGenView.btnGoToPrintPage
    property alias barcodePrintSearchInput: categoryView.barcodePrintSearchInput
    property alias btnSelectAllBooks: categoryView.btnSelectAllBooks
    property alias btnPrintSelectedPdf: categoryView.btnPrintSelectedPdf
    property alias btnExportPdfSheet: categoryView.btnExportPdfSheet
    property alias genBarcodesList: categoryView.genBarcodesList
    property alias genBarcodesModel: categoryView.genBarcodesModel
    property alias genPdfStatusText: categoryView.genPdfStatusText
    property alias selectedBooksCountText: categoryView.selectedBooksCountText
    property alias selectedStickersCountText: categoryView.selectedStickersCountText
    property alias estimatedPagesText: categoryView.estimatedPagesText
    property alias barcodeCategoryFilterCombo: categoryView.barcodeCategoryFilterCombo

    property alias categoryScreen: categoryView
    property alias categoryNameInput: barcodeGenView.categoryNameInput
    property alias btnAddCategory: barcodeGenView.btnAddCategory
    property alias categoryStatusText: barcodeGenView.categoryStatusText
    property alias categoryListView: barcodeGenView.categoryListView
    property alias categoryListModel: barcodeGenView.categoryListModel

    property alias settingsView: settingsView
    property alias sidebarNav: sidebarNav
    property alias navBtnSettings: sidebarNav.navBtnSettings

    // Dialog aliases
    property alias addBookDialog: bookDialogs.addBookDialog
    property alias newBookTitle: bookDialogs.newBookTitle
    property alias newBookIsbn: bookDialogs.newBookIsbn
    property alias newBookAuthor: bookDialogs.newBookAuthor
    property alias newBookBarcodes: bookDialogs.newBookBarcodes
    property alias addCopiesDialog: bookDialogs.addCopiesDialog
    property alias addCopiesCountInput: bookDialogs.addCopiesCountInput
    property alias barcodeConfirmDialog: bookDialogs.barcodeConfirmDialog
    property alias editBookDialog: bookDialogs.editBookDialog
    property alias editBookTitleInput: bookDialogs.editBookTitleInput
    property alias editBookAuthorInput: bookDialogs.editBookAuthorInput
    property alias editBookIsbnInput: bookDialogs.editBookIsbnInput
    property alias editBookCategoryCombo: bookDialogs.editBookCategoryCombo
    property alias editBookShelfInput: bookDialogs.editBookShelfInput
    property alias editBookCopiesInput: bookDialogs.editBookCopiesInput
    property alias editBookStatusText: bookDialogs.editBookStatusText
    property alias deleteBookDialog: bookDialogs.deleteBookDialog
    property alias deleteBookConfirmText: bookDialogs.deleteBookConfirmText
    property alias btnConfirmDeleteBook: bookDialogs.btnConfirmDeleteBook

    property alias renameCategoryDialog: categoryDialogs.renameCategoryDialog
    property alias renameCategoryInput: categoryDialogs.renameCategoryInput
    property alias renameStatusText: categoryDialogs.renameStatusText
    property alias btnSubmitRename: categoryDialogs.btnSubmitRename
    property alias reassignCategoryDialog: categoryDialogs.reassignCategoryDialog
    property alias reassignWarningText: categoryDialogs.reassignWarningText
    property alias reassignBooksList: categoryDialogs.reassignBooksList
    property alias reassignBooksModel: categoryDialogs.reassignBooksModel
    property alias targetCategoryCombo: categoryDialogs.targetCategoryCombo
    property alias targetCategoryComboModel: categoryDialogs.targetCategoryComboModel
    property alias btnConfirmReassignDelete: categoryDialogs.btnConfirmReassignDelete
    property alias simpleDeleteCategoryDialog: categoryDialogs.simpleDeleteCategoryDialog
    property alias simpleDeleteConfirmText: categoryDialogs.simpleDeleteConfirmText
    property alias btnConfirmSimpleDelete: categoryDialogs.btnConfirmSimpleDelete

    RowLayout {
        anchors.fill: parent
        spacing: 0

        // Collapsible & Resizable Accordion Sidebar Navigation
        SidebarNav {
            id: sidebarNav
            currentIndex: stackLayout.currentIndex
            uiScale: settingsView ? ((settingsView.currentFontSize / 14.0) * settingsView.currentUiScale) : 1.0
            onNavigateRequested: function(targetIndex) {
                window.navigateTo(targetIndex)
            }
            onWizardRequested: firstLaunchDialog.open()
        }

        // Content Area
        StackLayout {
            id: stackLayout
            objectName: "librarianStack"
            Layout.fillWidth: true
            Layout.fillHeight: true
            currentIndex: 0

            // 0. Book Catalog View (Searching Book)
            BookCatalogView {
                id: catalogView
                objectName: "bookCatalogView"
                onSearchRequested: window.searchBooks()
                onDetectChulabookRequested: window.detectChulabook()
                onOpenGeneratorRequested: {
                    window.initGeneratorPage()
                    stackLayout.currentIndex = 6
                }
                onOpenPrintPageRequested: {
                    window.loadPrintableBooks()
                    stackLayout.currentIndex = 7
                }
                onAddCopiesRequested: function(bookId, title) {
                    bookDialogs.openAddCopiesDialog(bookId, title)
                }
                onEditBookRequested: function(bookId, title, author, isbn, categoryId, shelf, totalCopies) {
                    bookDialogs.openEditBookDialog(bookId, title, author, isbn, categoryId, shelf, totalCopies)
                }
                onDeleteBookRequested: function(bookId, title) {
                    bookDialogs.openDeleteBookDialog(bookId, title)
                }
            }

            // 1. Circulation & Book Status View (Checkout/Return + Active Loans + Fines wrapped in one page)
            CirculationAndStatusView {
                id: circulationView
                currentCheckoutStudent: window.currentCheckoutStudent
                onLookupStudentRequested: window.lookupStudent()
                onCheckoutRequested: window.doCheckout()
                onReturnRequested: window.doReturn()
                onLoadActiveLoansRequested: window.loadActiveLoans()
                onLoadFinesRequested: window.loadFines()
            }

            // 2. LAN Server Settings View
            LanServerSettingsView {
                id: lanServerSettingsView
            }

            // 3. Student Export / Import / Sync View
            StudentSyncView {
                id: syncView
                onPreviewDiffRequested: window.previewDiff()
                onApplySyncRequested: window.applySync()
                onExportStudentSnapshotRequested: function(path) {
                    var res = JSON.parse(librarianAdmin.exportStudentSnapshot(path))
                    syncView.setExportStudentResult(res)
                }
            }

            // 4. Book Database Export / Import View
            BookTransferSettingsView {
                id: bookTransferSettingsView
                onExportRequested: function(path, fmt) {
                    var res = JSON.parse(librarianAdmin.exportBooksDatabase(path, fmt, bookTransferSettingsView.bookTransferCard.includeCirculation))
                    bookTransferSettingsView.bookTransferCard.setExportResult(res)
                }
                onPreviewRequested: function(path, mode) {
                    var res = JSON.parse(librarianAdmin.previewBooksImport(path, mode))
                    bookTransferSettingsView.bookTransferCard.setPreviewResult(res)
                }
                onImportRequested: function(path, mode) {
                    var res = JSON.parse(librarianAdmin.applyBooksImport(path, mode, "Librarian"))
                    bookTransferSettingsView.bookTransferCard.setImportResult(res)
                    if (res.ok) {
                        window.refreshAfterBookTransfer()
                    }
                }
            }

            // 5. Shared Audit Log View (from common_qml)
            AuditLogView {
                id: auditLogView
                title: "ประวัติกิจกรรมห้องสมุด (Audit Log)"
            }

            // 6. Book Registration & Category View (Adding Book)
            BookRegistrationView {
                id: barcodeGenView
                onBackToCatalogRequested: stackLayout.currentIndex = 0
                onBookSaved: {
                    window.searchBooks()
                    if (window._printableBooksLoaded || stackLayout.currentIndex === 7) {
                        window.loadPrintableBooks()
                    }
                }
                onEditCategoryRequested: function(catId, catName) {
                    categoryDialogs.openRenameCategoryDialog(catId, catName)
                }
                onDeleteCategoryRequested: function(catId, catName) {
                    categoryDialogs.requestDeleteCategory(catId, catName)
                }
                onCategoryAdded: {
                    barcodeGenView.loadCategoriesList()
                }
                onGoToPrintPageRequested: {
                    window.loadPrintableBooks()
                    stackLayout.currentIndex = 7
                }
                onAddCopiesRequested: function(bookId, title) {
                    bookDialogs.openAddCopiesDialog(bookId, title)
                }
                onEditBookRequested: function(bookId, title, author, isbn, categoryId, shelf, totalCopies) {
                    bookDialogs.openEditBookDialog(bookId, title, author, isbn, categoryId, shelf, totalCopies)
                }
                onDeleteBookRequested: function(bookId, title) {
                    bookDialogs.openDeleteBookDialog(bookId, title)
                }
            }

            // 7. Dedicated Barcode Printout Generator View (Barcode Book)
            BarcodePrintStudioView {
                id: categoryView
                onAddCopiesRequested: function(bookId, title) {
                    bookDialogs.openAddCopiesDialog(bookId, title)
                }
            }

            // 8. Visual & Font Settings View (Font Setting)
            SettingsView {
                id: settingsView
                objectName: "settingsView"
                targetWindow: window
                showLanServerCard: false
                showBookTransferCard: false
            }
        }
    }

    // Book Dialogs
    BookActionDialogs {
        id: bookDialogs
        rootWindow: window
    }

    // Category Dialogs
    CategoryActionDialogs {
        id: categoryDialogs
        rootWindow: window
    }

    // Setup Wizard Dialogs
    AppFileDialog {
        id: firstLaunchFileDialog
        objectName: "firstLaunchFileDialog"
        defaultSuffix: "sqlite"
        title: "เลือกไฟล์ข้อมูลนักเรียน (.sqlite Snapshot หรือ .xlsx Excel)"
        nameFilters: ["Student Data (*.sqlite *.xlsx *.xls *.db)", "All files (*)"]
        onAccepted: {
            var path = selectedFile.toString()
            firstLaunchDialog.statusText = "กำลังนำเข้าข้อมูลจาก: " + path + "..."
            var res = JSON.parse(librarianAdmin.importRoster(path, "Librarian"))
            if (res.ok) {
                firstLaunchDialog.statusText = "✓ นำเข้าข้อมูลนักเรียนสำเร็จเรียบร้อยแล้ว"
                searchBooks()
                firstLaunchTimer.start()
            } else {
                firstLaunchDialog.statusText = "✗ เกิดข้อผิดพลาด: " + res.error
            }
        }
    }

    Timer {
        id: firstLaunchTimer
        interval: 1200
        repeat: false
        onTriggered: {
            firstLaunchDialog.close()
        }
    }

    FirstLaunchDialog {
        id: firstLaunchDialog
        bannerIcon: "📚"
        bannerTitle: "ยินดีต้อนรับสู่ระบบห้องสมุดโรงเรียน"
        bannerSubtitle: "ยังไม่พบข้อมูลในระบบห้องสมุด หรือเป็นการเริ่มต้นใช้งานครั้งแรก"
        promptText: "คุณมีไฟล์ข้อมูลนักเรียนเพื่อนำเข้าหรือไม่?"
        explanationText: "• หากมีไฟล์ Snapshot / Excel: ระบบจะซิงค์บัญชีรายชื่อนักเรียนเพื่อเริ่มระบบยืม-คืนทันที\n• หากไม่มีไฟล์: ระบบจะสร้างฐานข้อมูลเปล่าตามกฎตาราง เพื่อให้พร้อมจัดการแคตตาล็อกหนังสือ"
        importButtonText: "📥 มีไฟล์ Snapshot / Excel — เลือกไฟล์นำเข้า"
        blankButtonText: "🆕 ไม่มีไฟล์ — สร้างฐานข้อมูลเปล่า"
        onImportClicked: firstLaunchFileDialog.open()
        onBlankClicked: {
            var res = JSON.parse(librarianAdmin.initializeBlankDatabase("Librarian"))
            firstLaunchDialog.close()
            searchBooks()
        }
    }

    // -------------------------------------------------------------
    // Controller & Orchestration Functions
    // -------------------------------------------------------------

    function navigateTo(targetIndex) {
        if (targetIndex === 1) {
            loadActiveLoans()
            loadFines()
        } else if (targetIndex === 2) {
            lanServerSettingsView.refreshLanServerInfo()
        } else if (targetIndex === 5) {
            loadLogs()
        } else if (targetIndex === 6) {
            initGeneratorPage()
        } else if (targetIndex === 7) {
            loadPrintableBooks()
        }
        stackLayout.currentIndex = targetIndex
    }

    function searchBooks() {
        catalogModel.clear()
        var catId = 0
        if (catalogCategoryCombo && catalogCategoryCombo.currentIndex > 0
                && catalogCategoryCombo.currentIndex < catalogCategoryModel.count) {
            catId = catalogCategoryModel.get(catalogCategoryCombo.currentIndex).category_id
        }
        var results = JSON.parse(librarianAdmin.searchBooks(catalogSearchInput.text, catId))
        for (var i = 0; i < results.length; i++) catalogModel.append(results[i])
    }

    function detectChulabook() {
        catalogView.chulabookStatus = "กำลังตรวจสอบ..."
        var res = JSON.parse(librarianAdmin.detectChulabookBooks())
        if (!res.ok) {
            catalogView.chulabookStatus = "✗ " + (res.error || "cannot detect")
            return
        }
        catalogView.chulabookBooks = res.books
        catalogView.chulabookStatus = res.count
            ? "พบ " + res.count + " เล่มที่พบเฉพาะใน Chulabook"
            : "ไม่พบหนังสือที่พบเฉพาะใน Chulabook"
        if (res.count > 0) {
            chulabookResultsModel.clear()
            for (var i = 0; i < res.books.length; i++) chulabookResultsModel.append(res.books[i])
            catalogView.chulabookDialogOpen = true
        }
    }

    function lookupStudent() {
        var results = JSON.parse(librarianAdmin.searchStudents(studentLookupInput.text))
        if (results.length > 0) {
            window.currentCheckoutStudent = results[0]
        } else {
            deskStatusText.text = "ไม่พบข้อมูลนักเรียน"
        }
    }

    function doCheckout() {
        if (!window.currentCheckoutStudent) {
            deskStatusText.text = "กรุณาเลือกนักเรียนผู้ยืมก่อน"
            return
        }
        if (!barcodeInput.text) {
            deskStatusText.text = "กรุณากรอกหรือสแกนบาร์โค้ด"
            return
        }
        var res = JSON.parse(librarianAdmin.checkout(window.currentCheckoutStudent.student_id, barcodeInput.text))
        deskStatusText.text = res.ok ? "ยืมหนังสือสำเร็จ! กำหนดคืน: " + res.data.due_at.substring(0, 10) : "ไม่สามารถยืมได้: " + res.error
        barcodeInput.text = ""
    }

    function doReturn() {
        if (!barcodeInput.text) {
            deskStatusText.text = "กรุณากรอกหรือสแกนบาร์โค้ดเล่มที่ต้องการคืน"
            return
        }
        var retRes = JSON.parse(librarianAdmin.returnByBarcode(barcodeInput.text))
        deskStatusText.text = retRes.ok ? "คืนหนังสือสำเร็จเรียบร้อย" : ("คืนหนังสือไม่สำเร็จ: " + retRes.error)
        if (retRes.ok) barcodeInput.text = ""
    }

    function loadActiveLoans() {
        activeLoanModel.clear()
        var loans = JSON.parse(librarianAdmin.getActiveLoans())
        for (var i = 0; i < loans.length; i++) activeLoanModel.append(loans[i])
    }

    function loadFines() {
        fineModel.clear()
        var fines = JSON.parse(librarianAdmin.listFines())
        for (var i = 0; i < fines.length; i++) fineModel.append(fines[i])
    }

    function loadLogs() {
        logModel.clear()
        var logs = JSON.parse(librarianAdmin.getActivityLogs())
        for (var i = 0; i < logs.length; i++) logModel.append(logs[i])
    }

    function previewDiff() {
        var res = JSON.parse(
            librarianAdmin.previewStudentSync(snapshotPathInput.text, syncView.selectedMissingPolicy)
        )
        syncView.setPreviewResult(res)
    }

    function applySync() {
        var res = JSON.parse(
            librarianAdmin.applyStudentSync(
                snapshotPathInput.text,
                "merge",
                syncView.selectedMissingPolicy,
                "LIBRARIAN"
            )
        )
        syncView.setApplyResult(res)
    }

    // Forwarding to Barcode Generator View
    function initGeneratorPage() {
        barcodeGenView.initGeneratorPage()
    }

    function loadBooksForExistingSelector() {
        barcodeGenView.loadBooksForExistingSelector()
        barcodeGenView.loadInventoryGrid()
        barcodeGenView.updateGenPreview()
    }

    function updateGenPreview() {
        barcodeGenView.updateGenPreview()
    }

    function executeGenerateAndSave() {
        barcodeGenView.executeGenerateAndSave()
    }

    function exportGenPdf() {
        categoryView.exportAllBooksPdf()
    }

    // Forwarding to Dedicated Barcode Printout Generator View
    function loadPrintableBooks(query) {
        window._printableBooksLoaded = true
        categoryView.loadPrintableBooks(query || "")
    }

    function deselectAllPrintableBooks() {
        categoryView.deselectAllPrintableBooks()
    }

    function selectAllPrintableBooks() {
        categoryView.selectAllPrintableBooks()
    }

    function setPrintableBookSelected(index, isSelected) {
        categoryView.setPrintableBookSelected(index, isSelected)
    }

    function exportSelectedBooksPdf() {
        categoryView.exportSelectedBooksPdf()
    }

    function exportAllBooksPdf() {
        categoryView.exportAllBooksPdf()
    }

    // Forwarding to Category Management View & Dialogs
    function loadCategoriesList() {
        barcodeGenView.loadCategoriesList()
    }

    function refreshAfterBookTransfer() {
        catalogView.loadCategories()
        searchBooks()
        barcodeGenView.loadCategoriesList()
        if (window._printableBooksLoaded || stackLayout.currentIndex === 7) {
            loadPrintableBooks()
        }
    }

    function addNewCategory() {
        barcodeGenView.addNewCategory()
    }

    function openRenameCategoryDialog(catId, catName) {
        categoryDialogs.openRenameCategoryDialog(catId, catName)
    }

    function submitRenameCategory() {
        categoryDialogs.submitRenameCategory()
    }

    function requestDeleteCategory(catId, catName) {
        categoryDialogs.requestDeleteCategory(catId, catName)
    }

    function executeReassignAndDelete() {
        categoryDialogs.executeReassignAndDelete()
    }

    function executeDirectDelete() {
        categoryDialogs.executeDirectDelete()
    }

    // Forwarding to Book Dialogs
    function openEditBookDialog(bookId, title, author, isbn, categoryId, shelf, totalCopies) {
        bookDialogs.openEditBookDialog(bookId, title, author, isbn, categoryId, shelf, totalCopies)
    }

    function openAddCopiesDialog(bookId, title) {
        bookDialogs.openAddCopiesDialog(bookId, title)
    }

    function submitEditBook() {
        bookDialogs.submitEditBook()
    }

    function openDeleteBookDialog(bookId, title) {
        bookDialogs.openDeleteBookDialog(bookId, title)
    }

    function executeDeleteBook() {
        bookDialogs.executeDeleteBook()
    }

    Component.onCompleted: {
        if (typeof librarianAdmin !== "undefined" && librarianAdmin !== null) {
            searchBooks()
            if (librarianAdmin.isFirstLaunch()) {
                firstLaunchDialog.open()
            }
        }
    }
}
