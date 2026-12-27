"""Circulation (loans, renewals, history, fines) @Slot mixin for LibrarianAdminAdapter."""

import json

from apps.librarian_management_app.adapters.adapter_helpers import _json_result
from core.shared.qt_compat import Slot, _sanitize_for_qml
from core.shared.result_guards import safe_slot_list, safe_slot_result


class CirculationAdapterMixin:
    """Checkout, return, renew, loan history, and fine management slots."""

    @Slot(int, str, result=str)
    @safe_slot_result(logger_name="smte.librarian")
    def checkout(self, student_id: int, barcode: str) -> str:
        """Checkout book copy to student."""
        res = self.loan_svc.checkout(student_id=student_id, barcode=barcode)
        return _json_result(res.ok, res.data, res.error)

    @Slot(int, result=str)
    @safe_slot_result(logger_name="smte.librarian")
    def returnBook(self, loan_id: int) -> str:
        """Return book copy."""
        res = self.loan_svc.return_book(loan_id)
        return _json_result(res.ok, res.data, res.error)

    @Slot(str, result=str)
    @safe_slot_result(logger_name="smte.librarian")
    def returnByBarcode(self, barcode: str) -> str:
        """Return book copy directly by barcode without loading all active loans."""
        res = self.loan_svc.return_by_barcode(barcode, actor="Librarian")
        return _json_result(res.ok, res.data, res.error)

    @Slot(int, result=str)
    @safe_slot_result(logger_name="smte.librarian")
    def renewLoan(self, loan_id: int) -> str:
        """Extend due date."""
        res = self.loan_svc.renew(loan_id)
        return _json_result(res.ok, res.data, res.error)

    @Slot(result=str)
    @safe_slot_list(logger_name="smte.librarian")
    def getActiveLoans(self) -> str:
        """Fetch all currently borrowed books."""
        res = self.loan_svc.get_active_loans()
        return json.dumps(_sanitize_for_qml(res.data) if res.ok else [])

    @Slot(int, result=str)
    @safe_slot_list(logger_name="smte.librarian")
    def getStudentBorrowHistory(self, student_id: int) -> str:
        """Fetch borrow history for student."""
        res = self.loan_svc.get_student_history(student_id)
        return json.dumps(_sanitize_for_qml(res.data) if res.ok else [])

    @Slot(int, result=str)
    @safe_slot_list(logger_name="smte.librarian")
    def getCopyBorrowHistory(self, copy_id: int) -> str:
        """Fetch lending trail for copy."""
        res = self.loan_svc.get_copy_history(copy_id)
        return json.dumps(_sanitize_for_qml(res.data) if res.ok else [])

    @Slot(result=str)
    @safe_slot_list(logger_name="smte.librarian")
    def listFines(self) -> str:
        """Fetch all fines."""
        res = self.fine_svc.list_fines()
        return json.dumps(_sanitize_for_qml(res.data) if res.ok else [])

    @Slot(int, result=str)
    @safe_slot_result(logger_name="smte.librarian")
    def payFine(self, fine_id: int) -> str:
        """Pay fine."""
        res = self.fine_svc.record_payment(fine_id)
        return json.dumps({"ok": res.ok, "error": res.error})
