"""Report schemas: upload results, listings, and page-level provenance."""

from __future__ import annotations

from pydantic import BaseModel


class ReportOut(BaseModel):
    id: str
    user_id: str
    original_filename: str
    file_hash: str
    report_date: str | None
    upload_time: str
    version: int
    status: str          # received|extracting|indexing|ready|failed
    page_count: int | None
    error_message: str | None
    chunk_count: int | None = 0


class PageOut(BaseModel):
    page_number: int
    extraction_method: str   # native|ocr|failed
    text_length: int
    quality: str             # good|sparse|uncertain|failed
    extracted_text: str


class ReportStatusOut(BaseModel):
    id: str
    status: str
    page_count: int | None
    chunk_count: int
    error_message: str | None
    file_hash: str | None = None
    job_id: str | None = None


class TrendPoint(BaseModel):
    date: str
    value: float
    flag: str = "NORMAL"
    report_id: str | None = None
    page_number: int | None = None
    unit: str | None = None


class TrendOut(BaseModel):
    test_name: str
    unit: str
    units: list[str] = []
    unit_mismatch: bool = False
    conflict_dates: list[str] = []
    points: list[TrendPoint]
    trend_direction: str  # rising | falling | stable | single_reading | units_differ: the sign only, never a judgement
    start_value: float | None = None
    latest_value: float | None = None


class ComparisonRow(BaseModel):
    test: str
    category: str = "General"
    unit: str
    baseline: str | float | None = None
    followup: str | float | None = None
    baseline_unit: str = ""
    followup_unit: str = ""
    delta: float | None = None   # absent when the units differ: values are never subtracted across units
    delta_label: str = "unchanged"
    status: str = "unchanged"    # higher | lower | unchanged | one_report | units_differ: the sign only, never a judgement
    citation: str = "p. 1"


class ComparisonSummary(BaseModel):
    higher: int = 0
    lower: int = 0
    unchanged: int = 0
    one_report: int = 0
    units_differ: int = 0
    total: int = 0


class ComparisonOut(BaseModel):
    baseline_report_id: str | None = None
    followup_report_id: str | None = None
    baseline_filename: str | None = None
    followup_filename: str | None = None
    baseline_date: str | None = None
    followup_date: str | None = None
    rows: list[ComparisonRow]
    summary: ComparisonSummary


class MeasurementOut(BaseModel):
    """One value read from a report, with the report's own reference range and its exact location."""
    test_name: str
    category: str = "General"
    value: float
    unit: str = ""
    reference_range: str | None = None
    range_low: float | None = None
    range_high: float | None = None
    flag: str = "NORMAL"          # NORMAL | LOW | HIGH | ...
    # printed = the report printed the flag; range = worked out from the printed range; none = neither was
    # printed, so the flag above is only a placeholder and the value has NOT been assessed against anything.
    flag_basis: str = "printed"
    range_printed: bool = True    # False when the report prints no reference range for this test
    page_number: int
    chunk_id: str
    char_start: int               # offsets into that page's extracted_text
    char_end: int
    span_exact: bool = True       # False when only the chunk span could be given
    conflict: bool = False        # True when the same test is printed again in this report with another value
    alternate_values: list[dict] = []   # those other printings, each with its own page and character span


class ChunkOut(BaseModel):
    chunk_id: str
    report_id: str
    page_number: int
    sequence: int
    section: str | None = None
    char_start: int
    char_end: int
    text: str
