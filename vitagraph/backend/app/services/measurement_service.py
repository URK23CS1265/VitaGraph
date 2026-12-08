"""Per-report measurements with the report's own reference ranges and exact character spans.

Values come from the same extractor that feeds the knowledge graph, so the Library, the graph and
the answers always agree. Nothing is typed in: the reference range is the text printed in the
report, and the character span points into the stored page text so a UI can highlight the exact
characters the value was read from.
"""

from __future__ import annotations

import re

from fastapi import HTTPException

from app.core.database import get_db
from app.graph import extractor

_NUMBER = re.compile(r"\d[\d,]*(?:\.\d+)?")
_RANGE = re.compile(r"(\d[\d,]*(?:\.\d+)?)\s*(?:[-–—]|\bto\b)\s*(\d[\d,]*(?:\.\d+)?)", re.IGNORECASE)
_UPPER_ONLY = re.compile(r"(?:<|≤|up to|below|under)\s*=?\s*(\d[\d,]*(?:\.\d+)?)", re.IGNORECASE)
_LOWER_ONLY = re.compile(r"(?:>|≥|above|over)\s*=?\s*(\d[\d,]*(?:\.\d+)?)", re.IGNORECASE)


def _to_float(token: str) -> float | None:
    try:
        return float(token.replace(",", ""))
    except ValueError:
        return None


def parse_range(reference_range: str | None) -> tuple[float | None, float | None]:
    """Return (low, high) numbers from a printed reference range, or (None, None)."""
    if not reference_range:
        return None, None
    m = _RANGE.search(reference_range)
    if m:
        return _to_float(m.group(1)), _to_float(m.group(2))
    m = _UPPER_ONLY.search(reference_range)
    if m:
        return None, _to_float(m.group(1))
    m = _LOWER_ONLY.search(reference_range)
    if m:
        return _to_float(m.group(1)), None
    return None, None


def _locate(page_text: str, chunk_start: int, chunk_end: int, value: float, test_name: str,
            printed_name: str | None = None, after: int = 0) -> tuple[int, int, bool]:
    """Find the character span of `value` inside the chunk's part of the page text.

    The span starts at the first number equal to `value` that follows the test name as it is PRINTED (the extractor
    reports it), so a number that is also a range bound or sits in an earlier row is never picked. `after` lets the
    caller skip an earlier printing of the same test in the same chunk. Falls back to the chunk span itself
    (span_exact False) when the number cannot be pinned down, never to a made-up position.
    """
    lo = max(0, chunk_start)
    hi = min(len(page_text), chunk_end + 1)
    window = page_text[lo:hi]
    low_window = window.lower()
    best: tuple[int, int] | None = None
    anchors = [a for a in (printed_name, test_name) if a]
    for anchor in anchors:
        pos = low_window.find(anchor.lower(), max(0, after))
        if pos < 0:
            continue
        for m in _NUMBER.finditer(window, pos + len(anchor)):
            if _to_float(m.group(0)) == value:
                return lo + m.start(), lo + m.end(), True
    first_word = (re.split(r"[\s,(]+", test_name.strip().lower()) or [""])[0]
    for m in _NUMBER.finditer(window, max(0, after)):
        if _to_float(m.group(0)) != value:
            continue
        before = window[max(0, m.start() - 90): m.start()].lower()
        if first_word and first_word in before:
            return lo + m.start(), lo + m.end(), True
        if best is None:
            best = (lo + m.start(), lo + m.end())
    if best is not None:
        return best[0], best[1], True
    return lo, hi, False


def list_report_measurements(report_id: str) -> list[dict]:
    """One row per test found in the report (first occurrence in page order)."""
    with get_db() as db:
        report = db.execute("SELECT id, report_date FROM reports WHERE id = ?", (report_id,)).fetchone()
        if not report:
            raise HTTPException(status_code=404, detail="Report not found.")
        pages = {
            r["page_number"]: r["extracted_text"]
            for r in db.execute(
                "SELECT page_number, extracted_text FROM report_pages WHERE report_id = ?", (report_id,)
            ).fetchall()
        }
        chunks = db.execute(
            "SELECT id, page_number, text, char_start, char_end FROM report_chunks "
            "WHERE report_id = ? ORDER BY page_number, sequence",
            (report_id,),
        ).fetchall()

    by_name: dict[str, dict] = {}
    out: list[dict] = []
    for chunk in chunks:
        entities = extractor.extract_entities_from_chunk(
            chunk["text"],
            chunk_id=chunk["id"],
            report_id=report_id,
            page_number=chunk["page_number"],
            date=report["report_date"],
        )
        printed_at: dict[str, int] = {}   # where in this chunk each printed name was last used
        for ent in entities:
            name = ent["test_name"]
            page_text = pages.get(chunk["page_number"], "")
            printed = ent.get("printed_name")
            after = printed_at.get((printed or name).lower(), 0)
            start, end, exact = _locate(page_text, chunk["char_start"], chunk["char_end"], ent["value"], name,
                                        printed, after)
            if exact:
                printed_at[(printed or name).lower()] = max(0, end - max(0, chunk["char_start"]))
            low, high = parse_range(ent.get("reference_range"))
            flag_basis = ent.get("flag_basis") or ("printed" if ent.get("flag") not in (None, "NORMAL") else "none")
            row = {
                "test_name": name,
                "category": ent.get("category") or "General",
                "value": ent["value"],
                "unit": ent.get("unit") or "",
                "reference_range": ent.get("reference_range"),
                "range_low": low,
                "range_high": high,
                "flag": ent.get("flag") or "NORMAL",
                # printed: the report itself printed the flag; range: derived from the printed reference range;
                # none: no flag and no usable range were printed, so "NORMAL" below is a placeholder, not a finding
                "flag_basis": flag_basis,
                "range_printed": bool(ent.get("reference_range")),
                "page_number": chunk["page_number"],
                "chunk_id": chunk["id"],
                "char_start": start,
                "char_end": end,
                "span_exact": exact,
                "conflict": False,
                "alternate_values": [],
            }
            first = by_name.get(name.lower())
            if first is None:
                by_name[name.lower()] = row
                out.append(row)
                continue
            # The same test printed again in this report. A repeat with another value is surfaced, never dropped
            # silently and never allowed to replace the first value.
            if abs(float(first["value"]) - float(row["value"])) > 1e-9 or first["unit"] != row["unit"]:
                first["conflict"] = True
                first["alternate_values"].append({
                    k: row[k] for k in ("value", "unit", "reference_range", "flag", "page_number", "chunk_id",
                                        "char_start", "char_end", "span_exact")
                })
    return out
