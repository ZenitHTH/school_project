from dataclasses import dataclass


@dataclass
class LibraryPolicy:
    """Configurable library business rules."""
    loan_duration_days: int = 14
    max_active_loans: int = 3
    max_renewals: int = 1
    overdue_fine_per_day: float = 5.0
    max_overdue_fine: float = 200.0
    unpaid_fines_threshold: float = 50.0
    lost_book_fee: float = 150.0


DEFAULT_POLICY = LibraryPolicy()
BARCODE_PREFIX = "SMTE"
VALID_COPY_STATUSES = frozenset(
    {"available", "on_loan", "lost", "damaged", "retired", "disposed"}
)


def format_barcode(book_id: int, seq: int) -> str:
    """Format standardized library barcode."""
    return f"{BARCODE_PREFIX}-{book_id:05d}-{seq:02d}"
