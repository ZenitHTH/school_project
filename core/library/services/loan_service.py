import datetime
import logging
import sqlite3
from typing import Any, Dict, Optional
from core.shared.result import Result
from core.shared.result_guards import catch_result
from core.library.policy import DEFAULT_POLICY, LibraryPolicy
from core.library.services.fine_service import FineService
from core.library.services.reservation_service import ReservationService
from core.student.services.student_service import StudentService
from data.repositories import book_repo, loan_repo

logger = logging.getLogger("smte.library.loan")


class LoanService:
    def __init__(
        self,
        conn: sqlite3.Connection,
        policy: LibraryPolicy = DEFAULT_POLICY,
        fine_service: Optional[FineService] = None,
        reservation_service: Optional[ReservationService] = None,
        student_service: Optional[StudentService] = None,
    ):
        self.conn = conn
        self.policy = policy
        self.fine_service = fine_service or FineService(conn, policy)
        self.reservation_service = reservation_service or ReservationService(conn)
        self.student_service = student_service or StudentService(conn)

    def _check_student_eligibility(self, student_id: int) -> Optional[Result]:
        """Return a failure Result when the student may not borrow, else None.

        Checks in order: student exists, status is active, unpaid fines within
        the policy threshold, active loan count below the policy limit.
        """
        student_status = self.student_service.get_status(student_id)
        if not student_status:
            return Result.fail(f"Student {student_id} not found in local system")
        if student_status != "active":
            return Result.fail(
                f"Borrowing refused: student status is '{student_status}' (must be 'active')"
            )

        unpaid = self.fine_service.get_unpaid_total(student_id)
        if unpaid > self.policy.unpaid_fines_threshold:
            return Result.fail(
                f"Borrowing blocked: student has {unpaid:.2f} THB unpaid fines (threshold: {self.policy.unpaid_fines_threshold:.2f} THB)"
            )

        active_loans = loan_repo.get_active_loans_count(self.conn, student_id)
        if active_loans >= self.policy.max_active_loans:
            return Result.fail(
                f"Borrowing limit reached: student already has {active_loans} active loan(s) (maximum: {self.policy.max_active_loans})"
            )
        return None

    def _resolve_checkout_copy(
        self, book_id: Optional[int], barcode: Optional[str]
    ) -> Result:
        """Resolve the copy to check out by barcode or book id; failure Result when unavailable."""
        if barcode:
            copy = book_repo.get_copy_by_barcode(self.conn, barcode)
            if not copy:
                return Result.fail(f"No copy found with barcode '{barcode}'")
            if not copy["active"]:
                return Result.fail(f"Book '{copy['title']}' is retired")
            if copy["status"] != "available":
                return Result.fail(f"Copy with barcode '{barcode}' is not available (status: {copy['status']})")
            return Result.success(copy)
        if book_id is not None:
            copy = book_repo.get_available_copy(self.conn, book_id)
            if not copy:
                return Result.fail(f"No available copies for book ID {book_id}")
            return Result.success(copy)
        return Result.fail("Either barcode or book_id must be provided for checkout")

    def _assess_overdue_fine(
        self, loan: sqlite3.Row, loan_id: int, return_time: str, actor: Optional[str]
    ) -> Optional[Dict[str, Any]]:
        """Assess an overdue fine for a returned loan; None when not late or assessment fails."""
        fine_info: Optional[Dict[str, Any]] = None
        try:
            due_dt = datetime.datetime.fromisoformat(loan["due_at"])
            ret_dt = datetime.datetime.fromisoformat(return_time)
            if due_dt.tzinfo is not None and ret_dt.tzinfo is None:
                ret_dt = ret_dt.replace(tzinfo=datetime.timezone.utc)
            elif due_dt.tzinfo is None and ret_dt.tzinfo is not None:
                due_dt = due_dt.replace(tzinfo=datetime.timezone.utc)
            if ret_dt > due_dt:
                days_late = (ret_dt.date() - due_dt.date()).days
                if days_late > 0:
                    res_fine = self.fine_service.assess_overdue(loan_id, days_late, actor=actor)
                    if res_fine.ok:
                        fine_info = res_fine.data
        except Exception as fine_exc:
            logger.warning("Fine calculation failed for loan %s: %s", loan_id, fine_exc)
        return fine_info

    def _issue_loan(
        self, student_id: int, copy: sqlite3.Row, actor: Optional[str]
    ) -> Result:
        """Fulfill any ready reservation and persist the new loan record."""
        self.reservation_service.fulfill_ready_for_student(
            copy["book_id"], student_id, actor=actor
        )
        now = datetime.datetime.now(datetime.timezone.utc)
        borrowed_at = now.isoformat()
        due_at = (now + datetime.timedelta(days=self.policy.loan_duration_days)).isoformat()
        loan_id = loan_repo.create_loan(
            self.conn, copy["copy_id"], student_id, borrowed_at, due_at, actor=actor
        )
        return Result.success({
            "loan_id": loan_id, "copy_id": copy["copy_id"],
            "student_id": student_id, "due_at": due_at,
        })

    @catch_result(logger_name="smte.library.loan", default_error="Failed to complete checkout")
    def checkout(
        self,
        student_id: int,
        book_id: Optional[int] = None,
        barcode: Optional[str] = None,
        actor: Optional[str] = None,
    ) -> Result:
        """Process book checkout with all policy and student status validations."""
        ineligible = self._check_student_eligibility(student_id)
        if ineligible is not None:
            return ineligible
        copy_res = self._resolve_checkout_copy(book_id, barcode)
        if not copy_res.ok:
            return copy_res
        return self._issue_loan(student_id, copy_res.data, actor)

    @catch_result(logger_name="smte.library.loan", default_error="Failed to return book")
    def return_book(
        self,
        loan_id: int,
        returned_at: Optional[str] = None,
        actor: Optional[str] = None,
    ) -> Result:
        """
        Process book return, calculate overdue fines, and promote waiting reservations.
        """
        loan = loan_repo.get_loan(self.conn, loan_id)
        if not loan:
            return Result.fail(f"Loan {loan_id} not found")
        if loan["status"] == "returned":
            return Result.fail(f"Loan {loan_id} has already been returned")

        now = datetime.datetime.now(datetime.timezone.utc)
        return_time = returned_at or now.isoformat()

        loan_repo.return_loan(self.conn, loan_id=loan_id, returned_at=return_time, actor=actor)
        fine_info = self._assess_overdue_fine(loan, loan_id, return_time, actor)
        promoted_res = self.reservation_service.promote_next(loan["book_id"], actor=actor)

        return Result.success({
            "loan_id": loan_id,
            "returned_at": return_time,
            "fine": fine_info,
            "reservation_promoted": promoted_res is not None,
        })

    @catch_result(logger_name="smte.library.loan", default_error="Failed to return book by barcode")
    def return_by_barcode(
        self,
        barcode: str,
        returned_at: Optional[str] = None,
        actor: Optional[str] = None,
    ) -> Result:
        """Resolve an active/overdue loan by copy barcode and process return."""
        clean = (barcode or "").strip()
        if not clean:
            return Result.fail("กรุณาระบุบาร์โค้ดหนังสือ")
        copy = book_repo.get_copy_by_barcode(self.conn, clean)
        if not copy:
            return Result.fail(f"Copy with barcode '{clean}' not found")
        row = self.conn.execute(
            "SELECT loan_id FROM loans WHERE copy_id = ? AND status IN ('active', 'overdue')",
            (copy["copy_id"],),
        ).fetchone()
        if not row:
            return Result.fail("ไม่พบรายการยืมที่ค้างอยู่สำหรับบาร์โค้ดนี้")
        return self.return_book(row[0], returned_at=returned_at, actor=actor)

    @catch_result(logger_name="smte.library.loan", default_error="Failed to renew loan")
    def renew(self, loan_id: int, actor: Optional[str] = None) -> Result:
        """Extend due date if loan is active, within renewal limit, and unreserved."""
        loan = loan_repo.get_loan(self.conn, loan_id)
        if not loan:
            return Result.fail(f"Loan {loan_id} not found")
        if loan["status"] != "active":
            return Result.fail(f"Cannot renew loan in '{loan['status']}' status")
        if loan_repo.get_renewal_count(self.conn, loan_id) >= self.policy.max_renewals:
            return Result.fail(f"Renewal limit reached: maximum {self.policy.max_renewals} renewal(s) allowed")
        if self.reservation_service.has_waiting(loan["book_id"]):
            return Result.fail("Cannot renew: another student has an active reservation for this book")
        due_dt = datetime.datetime.fromisoformat(loan["due_at"])
        new_due = (due_dt + datetime.timedelta(days=self.policy.loan_duration_days)).isoformat()
        loan_repo.renew_loan(self.conn, loan_id=loan_id, new_due_at=new_due, actor=actor)
        return Result.success({"loan_id": loan_id, "new_due_at": new_due})

    @catch_result(logger_name="smte.library.loan", default_error="Failed to fetch active loans")
    def get_active_loans(self) -> Result:
        """Fetch all active and overdue loans."""
        rows = loan_repo.get_active_loans(self.conn)
        return Result.success([dict(r) for r in rows])

    @catch_result(logger_name="smte.library.loan", default_error="Failed to fetch overdue loans")
    def get_overdue_loans(self) -> Result:
        """Fetch loans currently overdue."""
        now_iso = datetime.datetime.now(datetime.timezone.utc).isoformat()
        rows = loan_repo.get_overdue_loans(self.conn, now_iso)
        return Result.success([dict(r) for r in rows])

    @catch_result(logger_name="smte.library.loan", default_error="Failed to fetch student loan history")
    def get_student_history(self, student_id: int) -> Result:
        """Get loan history for a student."""
        rows = loan_repo.get_student_loan_history(self.conn, student_id)
        return Result.success([dict(r) for r in rows])

    @catch_result(logger_name="smte.library.loan", default_error="Failed to fetch copy loan history")
    def get_copy_history(self, copy_id: int) -> Result:
        """Get lending history for a specific book copy."""
        rows = loan_repo.get_book_copy_loan_history(self.conn, copy_id)
        return Result.success([dict(r) for r in rows])
