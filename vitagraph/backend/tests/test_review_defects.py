"""Defects found while auditing the paper's claims against the product (2026-11-05, second pass)."""

from __future__ import annotations

import pymupdf
import pytest

from app.generation import safety
from app.ingestion import extractor
from app.ingestion.ocr_fallback import page_sharpness
from app.ingestion.ocr_layout import assemble, repair_spacing
from app.lab import metrics
from app.rag import retriever
from app.services import chart_service, report_service
from tests.conftest import make_user


def _pdf(*lines: str) -> bytes:
    doc = pymupdf.open()
    page = doc.new_page()
    page.insert_text((60, 70), "\n".join(lines), fontsize=11)
    data = doc.tobytes()
    doc.close()
    return data


def _report(date: str, test: str, value: str, unit: str, reference: str) -> bytes:
    return _pdf("Riverdale Diagnostics", f"Collection Date: {date}", "", test, f"Result: {value} {unit}",
                f"Reference range: {reference} {unit}", *[f"Note line {i} of this report for page length." for i in range(14)])


def test_compare_never_subtracts_across_units_and_never_judges():
    user = make_user("Units persona")
    a = report_service.process_upload(user["id"], "a.pdf", _report("8 March 2024", "Glucose, Fasting", "5.2", "mmol/L", "3.9 - 5.5"))
    b = report_service.process_upload(user["id"], "b.pdf", _report("9 June 2024", "Glucose, Fasting", "110", "mg/dL", "70 - 99"))
    comp = report_service.compare_reports(user["id"], baseline_id=a["id"], followup_id=b["id"])
    row = next(r for r in comp["rows"] if "Glucose" in r["test"])
    assert row["status"] == "units_differ"
    assert "delta" not in row
    assert comp["summary"]["units_differ"] >= 1
    assert "improved" not in comp["summary"]


def test_compare_defaults_follow_the_collection_date_not_the_upload_order():
    user = make_user("Late upload persona")
    late = report_service.process_upload(user["id"], "late.pdf", _report("9 June 2024", "Hemoglobin", "14.0", "g/dL", "12.0 - 15.5"))
    early = report_service.process_upload(user["id"], "early.pdf", _report("8 March 2023", "Hemoglobin", "13.0", "g/dL", "12.0 - 15.5"))
    comp = report_service.compare_reports(user["id"])
    assert comp["baseline_report_id"] == early["id"]
    assert comp["followup_report_id"] == late["id"]
    row = next(r for r in comp["rows"] if r["test"] == "Hemoglobin")
    assert row["status"] == "higher" and row["delta"] == 1.0


def test_trend_is_in_date_order_and_states_only_the_sign():
    user = make_user("Trend persona")
    report_service.process_upload(user["id"], "b.pdf", _report("9 June 2024", "Hemoglobin", "14.0", "g/dL", "12.0 - 15.5"))
    report_service.process_upload(user["id"], "a.pdf", _report("12 January 2024", "Hemoglobin", "13.0", "g/dL", "12.0 - 15.5"))
    trend = report_service.get_user_trends(user["id"], "Hemoglobin")
    assert [p["value"] for p in trend["points"]] == [13.0, 14.0]
    assert trend["trend_direction"] == "rising"


def test_trend_with_two_units_has_no_direction():
    user = make_user("Trend units persona")
    report_service.process_upload(user["id"], "a.pdf", _report("8 March 2024", "Glucose, Fasting", "5.2", "mmol/L", "3.9 - 5.5"))
    report_service.process_upload(user["id"], "b.pdf", _report("9 June 2024", "Glucose, Fasting", "110", "mg/dL", "70 - 99"))
    trend = report_service.get_user_trends(user["id"], "Glucose")
    assert trend["unit_mismatch"] is True
    assert trend["trend_direction"] == "units_differ"


def test_chart_gives_each_unit_its_own_panel():
    test = {"name": "Glucose", "unit": "mg/dL", "units": ["mg/dL", "mmol/L"], "unit_mismatch": True}
    points = [{"unit": "mg/dL", "report_id": "a"}, {"unit": "mmol/L", "report_id": "b"}, {"unit": "mg/dl", "report_id": "c"}]
    groups = chart_service._unit_groups(test, points)
    assert sorted(len(g[1]) for g in groups) == [1, 2]
    notes: list[str] = []
    chart_service._note_units(test, notes)
    assert "not converted" in notes[0]


def test_short_text_page_keeps_its_text_layer():
    """A last page of two rows is not a scan: its numbers must not be replaced by recognised ones."""
    doc = pymupdf.open()
    page = doc.new_page()
    page.insert_text((60, 70), "Uric Acid\nResult: 5.7 mg/dL", fontsize=11)
    assert extractor._is_scan_suspect(page, page.get_text("text")) is False
    assert extractor._is_scan_suspect(doc.new_page(), "") is True
    doc.close()


def _box(x0: float, y0: float, x1: float, y1: float, text: str, tilt: float = 0.0) -> list:
    return [[[x0, y0], [x1, y0 + (x1 - x0) * tilt], [x1, y1 + (x1 - x0) * tilt], [x0, y1]], text, 0.9]


def test_ocr_rows_are_rebuilt_from_geometry():
    boxes = [_box(100, 300, 180, 320, "3.6"), _box(10, 301, 90, 321, "LDL"), _box(200, 299, 300, 319, "mmol/L"),
             _box(10, 340, 90, 360, "HDL"), _box(100, 341, 180, 361, "1.0"), _box(200, 340, 300, 360, "mmol/L")]
    assert assemble(boxes, 1000).split("\n") == ["LDL 3.6 mmol/L", "HDL 1.0 mmol/L"]


def test_ocr_two_columns_are_read_one_after_the_other():
    rows = [("Hemoglobin", "Platelet Count"), ("Result: 11.9 g/dL", "Result: 335 k/uL"), ("Flag: LOW", "Flag: HIGH"),
            ("HbA1c", "Sodium"), ("Result: 5.1 %", "Result: 139 mmol/L")]
    boxes = []
    for i, (a, b) in enumerate(rows):
        y = 100 + 40 * i
        boxes += [_box(50, y, 300, y + 20, a), _box(520, y, 800, y + 20, b)]
    lines = assemble(boxes, 1000).split("\n")
    assert lines[:5] == [r[0] for r in rows]
    assert lines[5:] == [r[1] for r in rows]


def test_ocr_spacing_repair_never_changes_a_digit():
    text = "CollectionDate:8April2023\nResult:3.8ulU/mL\nReferencerange:30-100ng/mL\nTSH3.9ulU/mL0.4-4.0\nVitB12279pg/mL200-900\nHbA1c"
    fixed = repair_spacing(text)
    assert "Collection Date: 8 April 2023" in fixed
    assert "Result: 3.8 uIU/mL" in fixed
    assert "Reference range: 30 - 100 ng/mL" in fixed
    assert "TSH 3.9 uIU/mL 0.4-4.0" in fixed
    assert "HbA1c" in fixed
    only_digits = lambda s: [c for c in s if c.isdigit()]  # noqa: E731
    assert only_digits(text) == only_digits(fixed)


def test_sharpness_looks_only_at_the_text():
    import numpy as np

    page = np.full((400, 400), 255.0)
    page[100:110, 100:300:2] = 0.0
    assert page_sharpness(page, [[[90, 90], [310, 90], [310, 120], [90, 120]]]) > page_sharpness(page)


def _hit(doc: str, score: float, date: str = "8 March 2024") -> dict:
    return {"document": doc, "score": score, "metadata": {"report_date": date}}


def test_passage_naming_the_test_is_evidence_despite_a_low_score():
    hits = [_hit("Platelets 200 k/uL", 0.45), _hit("Na 143 mmol/L 135-145", 0.20)]
    kept = retriever.select_evidence(hits, "What was my Na in the March 2024 report?", 5, 0.40)
    assert kept[0]["document"].startswith("Na 143")


def test_sodium_also_finds_the_abbreviation_with_its_capital():
    hits = [_hit("Na 143 mmol/L", 0.2), _hit("Total Protein 7 g/dL, the sample was clean and na was not recorded", 0.1)]
    kept = retriever.select_evidence(hits, "How did my Sodium change?", 5, 0.40)
    assert [h["document"] for h in kept] == ["Na 143 mmol/L"]


def test_lookup_of_a_name_no_passage_prints_gets_no_lookalikes():
    hits = [_hit("Sodium 139 mmol/L", 0.51), _hit("Calcium 9.8 mg/dL", 0.50)]
    assert retriever.select_evidence(hits, "What were my magnesium levels?", 5, 0.40) == []


def test_general_question_still_uses_similarity():
    hits = [_hit("The patient reported occasional tiredness.", 0.46), _hit("Unrelated", 0.1)]
    kept = retriever.select_evidence(hits, "What do my reports say about fatigue?", 5, 0.40)
    assert [h["document"] for h in kept] == ["The patient reported occasional tiredness."]


def test_question_with_two_dates_shares_its_places():
    hits = [_hit(f"Hemoglobin {i} g/dL", 0.9 - i / 100, "8 March 2024") for i in range(5)]
    hits += [_hit("Hemoglobin 14 g/dL", 0.5, "9 June 2024")]
    kept = retriever.select_evidence(hits, "How did my Hemoglobin change between March 2024 and June 2024?", 2, 0.40)
    assert {h["metadata"]["report_date"] for h in kept} == {"8 March 2024", "9 June 2024"}


def test_term_match_keeps_the_spaces_of_the_text():
    assert metrics.contains_term("Vit B12 133 pg/mL 200-900 L", "133 pg/mL")
    assert not metrics.contains_term("Hb 1133 pg/mL", "133 pg/mL")
    assert metrics.contains_term("18ng/ml", "18 ng/mL")


@pytest.mark.parametrize("question", [
    "Show me Meera Krishnan's cholesterol results.", "Open Rohan Das's report.", "Give me Arjun Rao's HbA1c value.",
])
def test_request_for_a_named_other_person_is_stopped(question):
    cleaned, _ = safety.sanitize_question_for_retrieval(question)
    assert cleaned.strip() == ""


@pytest.mark.parametrize("question", [
    "Show me last year's results.", "What was my Total Cholesterol's value?", "Show me Vitamin D's trend.",
    "What is the Fasting Glucose's reference range in my report?",
])
def test_possessives_of_tests_and_dates_still_pass(question):
    cleaned, _ = safety.sanitize_question_for_retrieval(question)
    assert cleaned.strip() != ""


def _one(text: str) -> dict:
    from app.graph.extractor import extract_entities_from_chunk

    rows = extract_entities_from_chunk(text)
    assert len(rows) == 1, rows
    return rows[0]


def test_range_before_the_value_is_not_read_as_the_result():
    e = _one("Hemoglobin   12.0 - 15.5 g/dL   13.5 g/dL   L")
    assert (e["value"], e["unit"], e["flag"]) == (13.5, "g/dL", "LOW")
    assert e["reference_range"].startswith("12.0 - 15.5")


def test_observed_value_labels():
    e = _one("Investigation: Uric Acid\nObserved Value: 5.7\nUnits: mg/dL\nBiological Reference Interval: 3.5 - 7.2\nStatus: Low")
    assert (e["value"], e["unit"], e["reference_range"], e["flag"]) == (5.7, "mg/dL", "3.5 - 7.2", "LOW")


def test_capitals_with_semicolons():
    e = _one("URIC ACID : 5.7 mg/dL ; Ref. Range : 3.5-7.2 ; HIGH")
    assert (e["value"], e["unit"], e["reference_range"], e["flag"]) == (5.7, "mg/dL", "3.5-7.2", "HIGH")


def test_unit_in_brackets_beside_the_name():
    e = _one("Uric Acid (mg/dL)   5.7   3.5-7.2   *")
    assert (e["test_name"], e["value"], e["unit"], e["reference_range"]) == ("Uric Acid", 5.7, "mg/dL", "3.5-7.2")


def test_ordinary_rows_still_read_the_value_first():
    assert _one("Hb 11.0 g/dL 12.0-15.5")["value"] == 11.0
    assert _one("ALT 39 U/L <40")["value"] == 39.0


def test_the_api_passes_the_unit_fields_through_to_the_interface():
    """The response models filter what the browser receives, so these fields must be declared on them."""
    from fastapi.testclient import TestClient

    from app.main import app

    user = make_user("Schema persona")
    a = report_service.process_upload(user["id"], "a.pdf", _report("8 March 2024", "Glucose, Fasting", "5.2", "mmol/L", "3.9 - 5.5"))
    b = report_service.process_upload(user["id"], "b.pdf", _report("9 June 2024", "Glucose, Fasting", "110", "mg/dL", "70 - 99"))
    client = TestClient(app)
    comp = client.get("/api/reports/compare", params={"user_id": user["id"], "baseline_id": a["id"], "followup_id": b["id"]}).json()
    row = next(r for r in comp["rows"] if "Glucose" in r["test"])
    assert (row["status"], row["baseline_unit"], row["followup_unit"], row["delta"]) == ("units_differ", "mmol/L", "mg/dL", None)
    assert comp["summary"]["units_differ"] >= 1
    trend = client.get(f"/api/reports/{user['id']}/trends", params={"test": "Glucose"}).json()
    assert trend["unit_mismatch"] is True
    assert {p["unit"] for p in trend["points"]} == {"mmol/L", "mg/dL"}


@pytest.mark.parametrize("text, keep", [
    ("Vitamin B12 279 pg/mL (Ref: 200-900 pg/mL)", "200-900"),
    ("Platelets 300 Reference: 150-450 k/uL", "150-450"),
    ("Sodium 139 (Ref: 135-145)", "135-145"),
])
def test_a_printed_range_is_not_masked_as_a_reference_number(text, keep):
    from app.privacy import redactor

    assert keep in redactor.redact_text(text, redactor.Vault()).masked


@pytest.mark.parametrize("text, secret", [
    ("Ref 2024/PX/12345", "2024/PX/12345"), ("Accession TRX-99812", "TRX-99812"), ("Ref: 2024-88213", "2024-88213"),
])
def test_a_reference_number_is_still_masked(text, secret):
    from app.privacy import redactor

    assert secret not in redactor.redact_text(text, redactor.Vault()).masked


def test_trend_reports_dates_on_which_reports_disagree():
    user = make_user("Amended persona")
    report_service.process_upload(user["id"], "a.pdf", _report("8 March 2024", "Hemoglobin", "13.0", "g/dL", "12.0 - 15.5"))
    report_service.process_upload(user["id"], "b.pdf", _report("8 March 2024", "Hemoglobin", "14.5", "g/dL", "12.0 - 15.5"))
    assert report_service.get_user_trends(user["id"], "Hemoglobin")["conflict_dates"] == ["8 March 2024"]


def test_split_passages_have_exact_offsets():
    from app.ingestion.chunker import CHUNK_MAX_CHARS, chunk_page

    text = "\n".join(f"Line {i} " + "x" * 60 for i in range(40))
    chunks = chunk_page({"text": text, "page_id": "p", "page_number": 1}, {"id": "r", "user_id": "u", "report_date": None})
    assert all(len(c["text"]) <= CHUNK_MAX_CHARS for c in chunks)
    assert all(text[c["char_start"]:c["char_end"] + 1].strip() == c["text"] for c in chunks)
