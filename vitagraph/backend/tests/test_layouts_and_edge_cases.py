"""Layout-independent extraction, entry-aware chunking, and the edge cases a laboratory report can contain:
no printed range, the same test printed twice, two reports of one date, and one test in two units."""

from __future__ import annotations

import pymupdf
import pytest

from app.graph.extractor import extract_entities_from_chunk
from app.ingestion import chunker
from app.services import measurement_service, report_service, series_service
from tests.conftest import make_user, sample_pdf


def _by_name(text: str) -> dict[str, dict]:
    return {e["test_name"]: e for e in extract_entities_from_chunk(text, "c1", "r1", 1, "2025-01-01")}


# ----------------------------------------------------------------------------------------- layouts ----

def test_inline_row_with_bracketed_range_and_trailing_flag():
    by = _by_name("Thyroid Stimulating Hormone (TSH): 4.4 uIU/mL (Ref: 0.4 - 4.0 uIU/mL) HIGH")
    assert by["TSH"]["value"] == 4.4 and by["TSH"]["reference_range"] == "0.4 - 4.0 uIU/mL"
    assert by["TSH"]["flag"] == "HIGH" and by["TSH"]["flag_basis"] == "printed"


def test_one_cell_per_line_table():
    by = _by_name("Hemoglobin\n11.0\ng/dL\n12.0 - 15.5 g/dL\nLOW\nVitamin D, 25-Hydroxy\n59\nnmol/L\n75 - 250 nmol/L\n")
    assert by["Hemoglobin"]["value"] == 11.0 and by["Hemoglobin"]["flag"] == "LOW"
    assert by["Vitamin D"]["unit"] == "nmol/L" and by["Vitamin D"]["flag"] == "LOW"
    assert by["Vitamin D"]["flag_basis"] == "range"


def test_compact_columns_with_flag_letter():
    by = _by_name("Vit D  29  nmol/L  75-250  L\nLDL-C  3.1  mmol/L  <2.6  H\nUric Acid  5.4  mg/dL  3.5-7.2")
    assert by["Vitamin D"]["flag"] == "LOW" and by["Vitamin D"]["reference_range"] == "75-250"
    assert by["LDL Cholesterol"]["flag"] == "HIGH"
    assert by["Uric Acid"]["value"] == 5.4, "'Uric Acid' must not be dropped as an identifier line"


def test_pipe_leader_and_to_range_rows():
    by = _by_name("LDL Cholesterol | 107 | mg/dL | <100 | HIGH\nHbA1c | 5.2 | % | 4.0-5.6 | ")
    assert by["LDL Cholesterol"]["flag"] == "HIGH" and by["HbA1c"]["reference_range"] == "4.0-5.6"
    by = _by_name("Sodium ........ 140 mmol/L [135 - 145 mmol/L]")
    assert by["Sodium"]["reference_range"] == "135 - 145 mmol/L"
    by = _by_name("Vitamin D, 25-Hydroxy: 28 ng/mL. Normal range 30 to 100 ng/mL. (LOW)")
    assert by["Vitamin D"]["unit"] == "ng/mL" and by["Vitamin D"]["flag"] == "LOW"
    assert measurement_service.parse_range("30 to 100 ng/mL") == (30.0, 100.0)
    assert measurement_service.parse_range("below 200 mg/dL") == (None, 200.0)


def test_identifier_lines_are_not_measurements():
    text = "Mobile: 937479 66549\nDOB: 02/12/1960\nCollection Date: 8 March 2024\nUHID: UH00621900"
    assert extract_entities_from_chunk(text) == []


def test_value_without_range_or_flag_says_so():
    by = _by_name("Serum Creatinine: 0.62 mg/dL")
    assert by["Creatinine"]["reference_range"] is None
    assert by["Creatinine"]["flag_basis"] == "none"


# ----------------------------------------------------------------------------------------- chunking ----

def test_an_entry_is_never_split_between_its_parts():
    june = (
        "Comprehensive Health Panel (Follow-up)\nHemoglobin\nResult: 14.1 g/dL\nReference range: 12.0 - 15.5 g/dL\n"
        "Vitamin D, 25-Hydroxy\nResult: 34 ng/mL\nReference range: 30 - 100 ng/mL\nCholesterol, Total\n"
        "Result: 198 mg/dL\nReference range: < 200 mg/dL\nLDL Cholesterol\nResult: 126 mg/dL\n"
        "Reference range: < 100 mg/dL\nFlag: HIGH\nHDL Cholesterol\nResult: 51 mg/dL\nReference range: > 40 mg/dL"
    )
    for size in (120, 200, 300, 600):
        chunks = chunker.chunk_page({"text": june}, {}, size)
        for c in chunks:
            t = c["text"]
            assert t.count("Result:") == t.count("Reference range:"), (size, t)
        ldl = next(c for c in chunks if "LDL Cholesterol" in c["text"])
        assert "Flag: HIGH" in ldl["text"], "the printed flag stays with its entry"


def test_table_cells_stay_together():
    cells = "Hemoglobin\n11.0\ng/dL\n12.0 - 15.5 g/dL\nLOW\n" * 1 + "".join(
        f"Test{i} Name\n{i}.5\nmg/dL\n1 - 9 mg/dL\nHIGH\n" for i in range(12))
    for c in chunker.chunk_page({"text": cells}, {}, 120):
        lines = c["text"].split("\n")
        assert lines[0].lower().startswith(("hemoglobin", "test")), c["text"]


# --------------------------------------------------------------------------------------- edge cases ----

def _pdf(lines: list[str]) -> bytes:
    doc = pymupdf.open()
    page = doc.new_page(width=595, height=842)
    y = 54
    for ln in lines:
        page.insert_text((54, y), ln, fontsize=10, fontname="helv")
        y += 14
    data = doc.tobytes()
    doc.close()
    return data


def test_same_test_printed_twice_with_different_values_is_surfaced():
    user = make_user("Conflict persona")
    pdf = _pdf(["Collection Date: 5 March 2024", "Comprehensive Health Panel",
                "LDL Cholesterol", "Result: 126 mg/dL", "Reference range: < 100 mg/dL", "",
                "Repeat Testing", "LDL Cholesterol", "Result: 141 mg/dL", "Reference range: < 100 mg/dL"] * 1)
    res = report_service.process_upload(user["id"], "conflict.pdf", pdf)
    assert res["status"] == "ready"
    rows = measurement_service.list_report_measurements(res["id"])
    ldl = next(r for r in rows if r["test_name"] == "LDL Cholesterol")
    assert ldl["value"] == 126.0, "the first printing stays the primary value"
    assert ldl["conflict"] is True
    assert [a["value"] for a in ldl["alternate_values"]] == [141.0]


def test_missing_range_is_not_reported_as_normal():
    user = make_user("No range persona")
    res = report_service.process_upload(user["id"], "norange.pdf", _pdf(
        ["Collection Date: 5 March 2024", "Sodium: 140 mmol/L", "Hemoglobin: 13.0 g/dL (Ref: 12.0 - 15.5 g/dL)"]))
    rows = {r["test_name"]: r for r in measurement_service.list_report_measurements(res["id"])}
    assert rows["Sodium"]["range_printed"] is False and rows["Sodium"]["flag_basis"] == "none"
    assert rows["Hemoglobin"]["range_printed"] is True and rows["Hemoglobin"]["flag_basis"] == "range"


def test_amended_report_and_mixed_units_are_flagged_in_the_series():
    user = make_user("Series persona")
    base = ["Collection Date: 9 April 2024", "Comprehensive Health Panel"]
    a = _pdf(base + ["LDL Cholesterol: 148 mg/dL (Ref: < 100 mg/dL) HIGH", "Fasting Glucose: 96 mg/dL (Ref: 70 - 99 mg/dL)"])
    b = _pdf(base + ["LDL Cholesterol: 139 mg/dL (Ref: < 100 mg/dL) HIGH", "Fasting Glucose: 96 mg/dL (Ref: 70 - 99 mg/dL)"])
    c = _pdf(["Collection Date: 2 October 2024", "Comprehensive Health Panel",
              "Fasting Glucose: 5.2 mmol/L (Ref: 3.9 - 5.5 mmol/L)"])
    for name, pdf in (("a.pdf", a), ("b.pdf", b), ("c.pdf", c)):
        assert report_service.process_upload(user["id"], name, pdf)["status"] == "ready"
    series_service.clear_cache()
    tests = {t["name"]: t for t in series_service.get_series(user["id"])["tests"]}
    ldl, glu = tests["LDL Cholesterol"], tests["Fasting Glucose"]
    assert all(p["conflict"] for p in ldl["points"]), "two reports of one date disagree on LDL"
    assert not any(p["conflict"] for p in glu["points"] if p["unit"] == "mg/dL"), "glucose agrees on that date"
    assert glu["unit_mismatch"] is True and set(glu["units"]) == {"mg/dL", "mmol/L"}
    assert ldl["unit_mismatch"] is False


def test_original_sample_panels_keep_every_printed_range_and_flag():
    user = make_user("Sample panels")
    res = report_service.process_upload(user["id"], "jun.pdf", sample_pdf("synthetic_panel_2025-06-20.pdf"))
    rows = {r["test_name"]: r for r in measurement_service.list_report_measurements(res["id"])}
    assert all(r["reference_range"] for r in rows.values()), "no reference range may be lost to a chunk boundary"
    assert rows["LDL Cholesterol"]["flag"] == "HIGH" and rows["LDL Cholesterol"]["flag_basis"] == "printed"
