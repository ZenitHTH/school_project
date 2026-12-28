import sqlite3
from typing import Any, Dict, List, Optional
from core.shared.result import Result
from core.shared.result_guards import catch_result
from core.library.policy import VALID_COPY_STATUSES, format_barcode
from data.repositories import book_repo


class CatalogService:
    def __init__(self, conn: sqlite3.Connection):
        self.conn = conn

    @catch_result(logger_name="smte.library.catalog", default_error="Failed to list categories")
    def list_categories(self) -> Result:
        """Fetch all categories."""
        rows = book_repo.list_categories(self.conn)
        return Result.success([dict(r) for r in rows])

    @catch_result(logger_name="smte.library.catalog", default_error="Failed to add category")
    def add_category(self, name: str) -> Result:
        """Add new category if name is non-empty."""
        if not name or not name.strip():
            return Result.fail("Category name cannot be empty")
        cat_id = book_repo.add_category(self.conn, name.strip())
        return Result.success({"category_id": cat_id, "name": name.strip()})

    @catch_result(logger_name="smte.library.catalog", default_error="Failed to rename category")
    def rename_category(self, category_id: int, new_name: str) -> Result:
        """Rename category with non-empty validation."""
        if not new_name or not new_name.strip():
            return Result.fail("Category name cannot be empty")
        book_repo.rename_category(self.conn, category_id, new_name.strip())
        return Result.success({"category_id": category_id, "name": new_name.strip()})

    @catch_result(logger_name="smte.library.catalog", default_error="Failed to fetch books in category")
    def get_books_in_category(self, category_id: int) -> Result:
        """Fetch books assigned to category."""
        rows = book_repo.get_books_by_category(self.conn, category_id)
        return Result.success([dict(r) for r in rows])

    @catch_result(logger_name="smte.library.catalog", default_error="Failed to delete category")
    def delete_category(self, category_id: int, reassign_to_id: Optional[int] = None) -> Result:
        """Delete category with optional book reassignment."""
        book_repo.delete_category(self.conn, category_id, reassign_to_id)
        return Result.success({"deleted": category_id, "reassigned_to": reassign_to_id})

    def _prepare_barcodes(
        self,
        book_id: int,
        copy_count: int,
        barcodes: Optional[List[str]],
        start_seq: int = 1,
    ) -> List[str]:
        """Generate formatted barcodes by count or clean explicit barcode list."""
        if copy_count > 0:
            return [
                format_barcode(book_id, seq)
                for seq in range(start_seq, start_seq + copy_count)
            ]
        if barcodes:
            return [b.strip() for b in barcodes if b.strip()]
        return []

    @staticmethod
    def _clean_isbn_arg(isbn: Optional[str]) -> Optional[str]:
        if not isbn or not str(isbn).strip():
            return None
        return str(isbn).strip() if book_repo._normalize_isbn(isbn) else None

    def _validate_add_book(self, title: str, isbn: Optional[str]) -> Optional[str]:
        if not title or not title.strip():
            return "Book title cannot be empty"
        clean_isbn = self._clean_isbn_arg(isbn)
        if clean_isbn and book_repo.get_active_book_by_isbn(self.conn, clean_isbn):
            return "Active book with this ISBN already exists"
        return None

    @catch_result(logger_name="smte.library.catalog", default_error="Failed to add book")
    def add_book(
        self,
        title: str,
        isbn: Optional[str] = None,
        author: Optional[str] = None,
        publisher: Optional[str] = None,
        category_id: Optional[int] = None,
        shelf_location: Optional[str] = None,
        barcodes: Optional[List[str]] = None,
        copy_count: int = 0,
        actor: Optional[str] = None,
    ) -> Result:
        """Add a book and optionally its physical copies."""
        err = self._validate_add_book(title, isbn)
        if err:
            return Result.fail(err)
        book_id = book_repo.add_book(
            self.conn,
            title=title.strip(),
            isbn=self._clean_isbn_arg(isbn),
            author=author.strip() if author else None,
            publisher=publisher.strip() if publisher else None,
            category_id=category_id,
            shelf_location=shelf_location.strip() if shelf_location else None,
            actor=actor,
        )
        gen_barcodes = self._prepare_barcodes(book_id, copy_count, barcodes)
        copy_ids = book_repo.add_copies(self.conn, book_id=book_id, barcodes=gen_barcodes, actor=actor) if gen_barcodes else []
        return Result.success({"book_id": book_id, "copy_ids": copy_ids, "barcodes": gen_barcodes})

    @catch_result(logger_name="smte.library.catalog", default_error="Failed to update book")
    def update_book(
        self,
        book_id: int,
        title: str,
        isbn: Optional[str] = None,
        author: Optional[str] = None,
        publisher: Optional[str] = None,
        category_id: Optional[int] = None,
        shelf_location: Optional[str] = None,
        actor: Optional[str] = None,
    ) -> Result:
        """Update book metadata."""
        if not title or not title.strip():
            return Result.fail("Book title cannot be empty")
        book_repo.update_book(
            self.conn,
            book_id=book_id,
            title=title.strip(),
            isbn=self._clean_isbn_arg(isbn),
            author=author.strip() if author else None,
            publisher=publisher.strip() if publisher else None,
            category_id=category_id,
            shelf_location=shelf_location.strip() if shelf_location else None,
            actor=actor,
        )
        return Result.success({"book_id": book_id})

    def _apply_copy_adjustment_in_tx(
        self,
        book_id: int,
        summary: Dict[str, Any],
        target_total: int,
        actor: Optional[str],
    ) -> tuple[str, List[str], List[str]]:
        current = summary["total_copies"]
        if target_total == current:
            return "unchanged", [], []
        if target_total > current:
            start_seq = book_repo.count_copies_ever(self.conn, book_id) + 1
            new_barcodes = self._prepare_barcodes(
                book_id, target_total - current, None, start_seq=start_seq
            )
            book_repo.add_copies_in_tx(self.conn, book_id=book_id, barcodes=new_barcodes, actor=actor)
            return "added", new_barcodes, []
        to_remove = current - target_total
        removable = sum(1 for c in summary["copies"] if c["can_remove"])
        if removable < to_remove:
            raise ValueError(
                f"ไม่สามารถลดเหลือ {target_total} เล่มได้ (มีเล่มว่างไม่ติดประวัติยืม {removable} เล่ม, กำลังยืม {summary['on_loan_copies']} เล่ม)"
            )
        removed = book_repo.remove_excess_copies_in_tx(self.conn, book_id, to_remove, actor=actor)
        return "reduced", [], removed

    @catch_result(logger_name="smte.library.catalog", default_error="Failed to update book and copies")
    def update_book_and_copies(
        self,
        book_id: int,
        title: str,
        target_total: int,
        isbn: Optional[str] = None,
        author: Optional[str] = None,
        publisher: Optional[str] = None,
        category_id: Optional[int] = None,
        shelf_location: Optional[str] = None,
        actor: Optional[str] = None,
    ) -> Result:
        """Atomically update book metadata and adjust total copy count in one transaction."""
        if not title or not title.strip():
            return Result.fail("Book title cannot be empty")
        if target_total < 1:
            return Result.fail("จำนวนเล่มต้องมีอย่างน้อย 1 เล่ม")
        try:
            with self.conn:
                book_repo.update_book_in_tx(
                    self.conn,
                    book_id=book_id,
                    title=title.strip(),
                    isbn=self._clean_isbn_arg(isbn),
                    author=author.strip() if author else None,
                    publisher=publisher.strip() if publisher else None,
                    category_id=category_id,
                    shelf_location=shelf_location.strip() if shelf_location else None,
                    actor=actor,
                )
                summary = book_repo.get_book_copy_breakdown(self.conn, book_id)
                action, added_barcodes, removed_barcodes = self._apply_copy_adjustment_in_tx(
                    book_id, summary, target_total, actor
                )
        except ValueError as exc:
            return Result.fail(str(exc))
        except sqlite3.IntegrityError:
            return Result.fail("One or more barcodes already exist in the system")
        return Result.success({
            "book_id": book_id,
            "action": action,
            "total_copies": target_total,
            "barcodes": added_barcodes,
            "removed_barcodes": removed_barcodes,
        })

    @catch_result(logger_name="smte.library.catalog", default_error="Failed to retire book")
    def retire_book(self, book_id: int, actor: Optional[str] = None) -> Result:
        """Soft-delete book and retire all its copies."""
        book_repo.retire_book(self.conn, book_id=book_id, actor=actor)
        return Result.success({"book_id": book_id})

    @catch_result(logger_name="smte.library.catalog", default_error="Failed to add copies")
    def add_copies(
        self,
        book_id: int,
        barcodes: Optional[List[str]] = None,
        additional_count: int = 0,
        actor: Optional[str] = None,
    ) -> Result:
        """Add physical copy barcodes (auto-generated by count or explicit list)."""
        start_seq = book_repo.count_copies_ever(self.conn, book_id) + 1 if additional_count > 0 else 1
        target_barcodes = self._prepare_barcodes(book_id, additional_count, barcodes, start_seq=start_seq)

        if not target_barcodes:
            return Result.fail("No valid barcodes or copy count provided")
        try:
            copy_ids = book_repo.add_copies(self.conn, book_id=book_id, barcodes=target_barcodes, actor=actor)
            return Result.success({
                "book_id": book_id,
                "copy_ids": copy_ids,
                "barcodes": target_barcodes,
            })
        except sqlite3.IntegrityError:
            return Result.fail("One or more barcodes already exist in the system")

    @catch_result(logger_name="smte.library.catalog", default_error="Failed to fetch copy summary")
    def get_book_copies_summary(self, book_id: int) -> Result:
        """Fetch copy breakdown and active barcodes for a book."""
        summary = book_repo.get_book_copy_breakdown(self.conn, book_id)
        return Result.success(summary)

    @catch_result(logger_name="smte.library.catalog", default_error="Failed to adjust total copies")
    def adjust_total_copies(
        self,
        book_id: int,
        target_total: int,
        actor: Optional[str] = None,
    ) -> Result:
        """Adjust total copies up (generate barcodes) or down (remove unloaned copies)."""
        if target_total < 1:
            return Result.fail("จำนวนเล่มต้องมีอย่างน้อย 1 เล่ม")
        summary = book_repo.get_book_copy_breakdown(self.conn, book_id)
        current = summary["total_copies"]
        if target_total == current:
            return Result.success({"book_id": book_id, "action": "unchanged", "total_copies": current})
        if target_total > current:
            return self.add_copies(book_id, additional_count=target_total - current, actor=actor)
        return self._reduce_copies(book_id, summary, current - target_total, target_total, actor)

    def _reduce_copies(
        self,
        book_id: int,
        summary: Dict[str, Any],
        to_remove: int,
        target_total: int,
        actor: Optional[str],
    ) -> Result:
        """Helper to validate and safely remove excess unloaned copies."""
        removable = sum(1 for c in summary["copies"] if c["can_remove"])
        if removable < to_remove:
            msg = f"ไม่สามารถลดเหลือ {target_total} เล่มได้ (มีเล่มว่างไม่ติดประวัติยืม {removable} เล่ม, กำลังยืม {summary['on_loan_copies']} เล่ม)"
            return Result.fail(msg)
        removed = book_repo.remove_excess_copies(self.conn, book_id, to_remove, actor=actor)
        return Result.success({
            "book_id": book_id,
            "action": "reduced",
            "removed_count": len(removed),
            "removed_barcodes": removed,
            "total_copies": target_total,
        })

    @catch_result(logger_name="smte.library.catalog", default_error="Failed to mark copy")
    def mark_copy(
        self,
        copy_id: int,
        status: str,
        reason: Optional[str] = None,
        actor: Optional[str] = None,
    ) -> Result:
        """Change copy status ('available', 'on_loan', 'lost', 'damaged', 'retired', 'disposed')."""
        if status not in VALID_COPY_STATUSES:
            return Result.fail(f"Invalid copy status '{status}'")
        current = self.conn.execute(
            "SELECT status FROM book_copies WHERE copy_id = ?", (copy_id,)
        ).fetchone()
        if current and current[0] == "disposed" and status != "disposed":
            return Result.fail("Cannot change status of a disposed copy (disposed is terminal)")
        if status == "disposed" and (not reason or not reason.strip()):
            return Result.fail("Disposed status requires a documented reason")
        clean_reason = reason.strip() if reason else None
        book_repo.mark_copy(self.conn, copy_id=copy_id, new_status=status, reason=clean_reason, actor=actor)
        return Result.success({"copy_id": copy_id, "status": status})

    @catch_result(logger_name="smte.library.catalog", default_error="Failed to fetch book")
    def get_book(self, book_id: int) -> Result:
        """Get book info with its list of physical copies."""
        b = book_repo.get_book(self.conn, book_id)
        if not b:
            return Result.fail(f"Book {book_id} not found")
        book_dict = dict(b)
        copies = book_repo.get_copies_for_book(self.conn, book_id)
        book_dict["copies"] = [dict(c) for c in copies]
        return Result.success(book_dict)

    @catch_result(logger_name="smte.library.catalog", default_error="Failed to lookup book by ISBN")
    def get_active_book_by_isbn(self, isbn: str) -> Result[Optional[Dict[str, Any]], str]:
        """Lookup active book by ISBN, returning None if not found."""
        row = book_repo.get_active_book_by_isbn(self.conn, isbn)
        return Result.success(dict(row) if row else None)

    @catch_result(logger_name="smte.library.catalog", default_error="Failed to lookup books by ISBN")
    def list_active_books_by_isbn(self, isbn: str) -> Result[List[Dict[str, Any]], str]:
        """Lookup all active books matching an ISBN, ordered by book_id DESC."""
        rows = book_repo.list_active_books_by_isbn(self.conn, isbn)
        return Result.success([dict(r) for r in rows])

    @catch_result(logger_name="smte.library.catalog", default_error="Catalog search failed")
    def search(
        self,
        query: str,
        category_id: Optional[int] = None,
        limit: int = 50,
        offset: int = 0,
    ) -> Result:
        """Search books with FTS5 and optional category filter."""
        rows = book_repo.search_books(
            self.conn,
            query=query,
            category_id=category_id,
            limit=limit,
            offset=offset,
        )
        return Result.success([dict(r) for r in rows])

    @catch_result(logger_name="smte.library.catalog", default_error="Failed to lookup barcode")
    def get_copy_by_barcode(self, barcode: str) -> Result:
        """Lookup physical copy by its unique barcode."""
        row = book_repo.get_copy_by_barcode(self.conn, barcode)
        if not row:
            return Result.fail(f"Copy with barcode '{barcode}' not found")
        return Result.success(dict(row))
