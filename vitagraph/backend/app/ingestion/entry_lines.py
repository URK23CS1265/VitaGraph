"""Line classifiers shared by the chunker and the measurement extractor.

A laboratory entry is a name followed by its parts: a value, a unit, a reference range and a flag. Different
laboratories print those parts differently: on labelled lines ("Result: 14.1 g/dL"), on one line
("Hemoglobin: 14.1 g/dL (Ref: 12.0 - 15.5) HIGH"), or one cell per line when a table is read as text. These
helpers say whether a line is a *continuation* of the entry above it, so that the chunker never closes a passage
between the parts of one entry and the extractor can read an entry whatever layout it came in.

Pure functions, no I/O.
"""

from __future__ import annotations

import re

_NUMBER = r"[<>≤≥]?\s*=?\s*\d[\d,]*(?:\.\d+)?"

# "Result: 14.1 g/dL", "Result 198 mg/dL", "Reference range: < 200 mg/dL", "Flag: HIGH"
LABEL_LINE = re.compile(
    r"^\s*(?P<label>observed\s*(?:value|result)|test\s*result|result|value|observed|finding|reference\s*range|"
    r"reference\s*interval|normal\s*range|biological\s*ref(?:erence)?\.?\s*(?:range|interval)|ref\.?\s*range|"
    r"reference|ref\.?|flag|status|interpretation|units?)\b\s*[:\-]?\s*(?P<rest>.*)$",
    re.IGNORECASE,
)
_RESULT_LABELS = {"result", "value", "observed", "finding"}
_FLAG_LABELS = {"flag", "status", "interpretation"}

FLAG_WORDS = {"LOW": "LOW", "L": "LOW", "HIGH": "HIGH", "H": "HIGH", "NORMAL": "NORMAL", "N": "NORMAL",
              "ABNORMAL": "ABNORMAL", "CRITICAL": "CRITICAL"}
FLAG_CELL = re.compile(r"^(?:LOW|HIGH|NORMAL|ABNORMAL|CRITICAL|low|high|normal|abnormal|critical|H|L)$")

VALUE_CELL = re.compile(rf"^{_NUMBER}$")
RANGE_TOKEN = re.compile(
    r"(?:[<>≤≥]\s*=?\s*\d[\d,]*(?:\.\d+)?"
    r"|(?:below|under|above|over)\s+\d[\d,]*(?:\.\d+)?"
    r"|\d[\d,]*(?:\.\d+)?\s*(?:[-–—]|\bto\b)\s*\d[\d,]*(?:\.\d+)?)"
    r"(?:\s*[A-Za-zμ%][A-Za-z0-9μ%/^.*]*)?",
    re.IGNORECASE,
)
RANGE_CELL = re.compile(r"^" + RANGE_TOKEN.pattern + r"$")

UNIT_WORDS = {"g", "mg", "ng", "pg", "ug", "μg", "mcg", "mmol", "nmol", "iu", "fl", "kg", "cm", "mm", "mmhg", "bpm",
              "u", "l", "ml", "dl", "meq", "mosm", "kpa", "lb", "cells", "ratio"}
UNIT_TOKEN = r"%|[A-Za-zμ][A-Za-z0-9μ%^.*]*(?:/[A-Za-zμ0-9^.*]+)*"
UNIT_CELL = re.compile(r"^(?:%|[A-Za-zμ][A-Za-z0-9μ^.*]*(?:/[A-Za-zμ0-9^.*]+)+|x\s*10\^?\d+/[A-Za-zμ]+)$")


def is_plausible_unit(token: str) -> bool:
    """A unit has a slash or a percent sign, or is one of a short list of bare units (kg, cm, mmol ...)."""
    t = (token or "").strip()
    if not t:
        return False
    return "/" in t or t == "%" or t.lower() in UNIT_WORDS


def label_of(line: str) -> tuple[str, str] | None:
    """('result' | 'range' | 'flag' | 'unit', rest of the line) when the line starts with a known label."""
    m = LABEL_LINE.match(line)
    if not m:
        return None
    label = re.sub(r"\s+", " ", m.group("label").lower().replace(".", ""))
    rest = m.group("rest").strip()
    if label in _RESULT_LABELS or label in ("observed value", "observed result", "test result"):
        return "result", rest
    if label in ("unit", "units"):
        return "unit", rest
    if label in _FLAG_LABELS:
        return "flag", rest
    return "range", rest


def is_reference_line(line: str) -> bool:
    lab = label_of(line.strip())
    return bool(lab and lab[0] == "range")


def is_flag_line(line: str) -> bool:
    lab = label_of(line.strip())
    return bool(lab and lab[0] == "flag")


def is_continuation_line(line: str) -> bool:
    """True when the line is a labelled part of an entry or a single table cell (value, unit, range, flag)."""
    s = line.strip()
    if not s:
        return False
    lab = label_of(s)
    if lab:
        # A label with an empty value is a table header cell ("Result", "Flag"), not a continuation.
        return bool(lab[1])
    return bool(VALUE_CELL.match(s) or RANGE_CELL.match(s) or UNIT_CELL.match(s) or FLAG_CELL.match(s))


def normalise_flag(token: str | None) -> str | None:
    if not token:
        return None
    t = token.strip().strip(".:()-–—").upper()
    return FLAG_WORDS.get(t)
