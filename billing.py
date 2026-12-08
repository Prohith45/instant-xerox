"""Authoritative PDF page counts, page selection, and integer-paise pricing."""

from decimal import Decimal
from pathlib import Path
import re
import sqlite3

from fastapi import HTTPException
import fitz


def count_pdf_pages(path: Path) -> int:
    try:
        with fitz.open(path) as document:
            if not document.is_pdf or document.needs_pass or document.page_count < 1:
                raise HTTPException(400, "Upload a readable, unencrypted PDF with at least one page.")
            return document.page_count
    except (fitz.FileDataError, fitz.EmptyFileError, RuntimeError, ValueError) as error:
        raise HTTPException(400, "Invalid or unreadable PDF.") from error


def parse_page_range(page_range: str, total_pages: int) -> int:
    """Return unique selected sides; overlapping selections never double-charge."""
    page_range = page_range.strip()
    if page_range.lower() == "all":
        return total_pages

    intervals = []
    for part in page_range.split(","):
        match = re.fullmatch(r"\s*([0-9]+)(?:\s*-\s*([0-9]+))?\s*", part)
        if not match:
            raise HTTPException(400, "Malformed page range. Use all, 1-5, or 1,3,5-8.")
        try:
            start = int(match[1])
            end = int(match[2]) if match[2] else start
        except ValueError as error:
            raise HTTPException(400, "Malformed page range.") from error
        if not 1 <= start <= end <= total_pages:
            raise HTTPException(400, f"Page ranges must be between 1 and {total_pages} in ascending order.")
        intervals.append((start, end))

    # Merge intervals without allocating a set containing every PDF page.
    selected = 0
    last_end = 0
    for start, end in sorted(intervals):
        selected += max(0, end - max(last_end, start - 1))
        last_end = max(last_end, end)
    return selected


def allocate_amount(connection: sqlite3.Connection, selected_pages: int, copies: int) -> float:
    """Call inside the same BEGIN IMMEDIATE transaction that inserts the job."""
    if copies < 1:
        raise HTTPException(400, "Copies must be a positive integer.")
    amount_paise = selected_pages * copies * 200
    occupied = {
        int(Decimal(str(row[0])) * 100)
        for row in connection.execute(
            "SELECT amount FROM jobs WHERE status = 'WAITING_PAYMENT'"
        )
    }
    while amount_paise in occupied:
        amount_paise += 1
    return float(Decimal(amount_paise) / 100)
