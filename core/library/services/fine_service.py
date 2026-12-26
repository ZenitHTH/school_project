import datetime
import sqlite3
from typing import Optional
from core.shared.result import Result
from core.shared.result_guards import catch_result
from core.library.policy import DEFAULT_POLICY, LibraryPolicy
from data.repositories import fine_repo, loan_repo


class FineService:
    def __init__(self, conn: sqlite3.Connection, policy: LibraryPolicy = DEFAULT_POLICY):
        self.conn = conn
        self.policy = policy

    @catch_result(logger_name="smte.library.fine", default_error="Failed to assess fine")
    def assess_overdue(
        self,
        loan_id: int,
        days_overdue: int,
        actor: Optional[str] = None,
    ) -> Result:
        """Calculate and assess overdue fine capped by max_overdue_fine."""
        if days_overdue <= 0:
            return Result.success(None)
        raw_amount = days_overdue * self.policy.overdue_fine_per_day
        final_amount = min(raw_amount, self.policy.max_overdue_fine)
        fine_id = fine_repo.create_fine(
            self.conn,
            loan_id=loan_id,
            amount=final_amount,
            reason=f"Overdue by {days_overdue} day(s)",
            actor=actor,
        )
        return Result.success({"fine_id": fine_id, "amount": final_amount})

    @catch_result(logger_name="smte.library.fine", default_error="Failed to assess lost book fee")
    def assess_lost_book(
        self,
        loan_id: int,
        custom_amount: Optional[float] = None,
        actor: Optional[str] = None,
    ) -> Result:
        """Assess lost book replacement fee."""
        loan = loan_repo.get_loan(self.conn, loan_id)
        if not loan:
            return Result.fail(f"Loan {loan_id} not found")
        if loan["status"] == "returned":
            return Result.fail(f"Cannot assess lost book fee on already-returned loan {loan_id}")
        amount = custom_amount if custom_amount is not None else self.policy.lost_book_fee
        fine_id = fine_repo.create_fine(
            self.conn,
            loan_id=loan_id,
            amount=amount,
            reason="Lost book fee",
            actor=actor,
        )
        return Result.success({"fine_id": fine_id, "amount": amount})

    @catch_result(logger_name="smte.library.fine", default_error="Failed to record fine payment")
    def record_payment(self, fine_id: int, actor: Optional[str] = None) -> Result:
        """Mark fine paid."""
        now_iso = datetime.datetime.now(datetime.timezone.utc).isoformat()
        fine_repo.record_payment(self.conn, fine_id=fine_id, paid_at=now_iso, actor=actor)
        return Result.success({"fine_id": fine_id, "paid_at": now_iso})

    def get_unpaid_total(self, student_id: int) -> float:
        """Get total unpaid fine balance for student."""
        return fine_repo.get_unpaid_fines_total(self.conn, student_id)

    @catch_result(logger_name="smte.library.fine", default_error="Failed to list fines")
    def list_fines(self, paid: Optional[bool] = None) -> Result:
        """List all fines."""
        rows = fine_repo.list_fines(self.conn, paid=paid)
        return Result.success([dict(r) for r in rows])
