from dataclasses import dataclass


@dataclass
class LibraryPolicy:
    """Configurable library business rules."""
    loan_duration_days: int = 14
    max_active_loans: int = 3
    max_renewals: int = 1


DEFAULT_POLICY = LibraryPolicy()
BARCODE_PREFIX = "SMTE"
VALID_COPY_STATUSES = frozenset(
    {"available", "on_loan", "lost", "damaged", "retired", "disposed"}
)


def format_barcode(book_id: int, seq: int) -> str:
    """Format standardized library barcode."""
    return f"{BARCODE_PREFIX}-{book_id:05d}-{seq:02d}"
