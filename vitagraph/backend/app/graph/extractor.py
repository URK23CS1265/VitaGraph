"""Medical observation entity extractor for health report chunks.

Parses unstructured and semi-structured laboratory report chunks to extract
canonical test names, quantitative values, measurement units, reference ranges,
diagnostic flags (NORMAL, LOW, HIGH), dates, and medical panel categories.
"""

from __future__ import annotations

import re
from typing import Any

# Canonical medical tests dictionary with aliases, standard categories, and default units
CANONICAL_TESTS = [
    {
        "name": "Hemoglobin",
        "category": "Complete Blood Count",
        "aliases": ["hemoglobin", r"\bhb\b", r"\bhgb\b"],
        "default_unit": "g/dL",
    },
    {
        "name": "Vitamin D",
        "category": "Vitamins",
        "aliases": [
            "vitamin d, 25-hydroxy",
            "vitamin d",
            r"\bvit d\b",
            "25-hydroxy",
            "25-oh vitamin d",
            "vitamind",
            r"vitamin\s*[-–—]?\s*d",
        ],
        "default_unit": "ng/mL",
    },
    {
        "name": "Total Cholesterol",
        "category": "Lipid Profile",
        "aliases": [
            "cholesterol, total",
            "total cholesterol",
            "serum cholesterol",
            r"total\s*[-–—]?\s*cholesterol",
            "total -cholesterol",
        ],
        "default_unit": "mg/dL",
    },
    {
        "name": "LDL Cholesterol",
        "category": "Lipid Profile",
        "aliases": ["ldl cholesterol", r"\bldl\b", "ldl-c"],
        "default_unit": "mg/dL",
    },
    {
        "name": "HDL Cholesterol",
        "category": "Lipid Profile",
        "aliases": ["hdl cholesterol", r"\bhdl\b", "hdl-c"],
        "default_unit": "mg/dL",
    },
    {
        "name": "Triglycerides",
        "category": "Lipid Profile",
        "aliases": ["triglycerides", "serum triglycerides"],
        "default_unit": "mg/dL",
    },
    {
        "name": "Fasting Glucose",
        "category": "Metabolic Panel",
        "aliases": ["fasting glucose", "fasting blood sugar", "glucose, fasting", r"\bfbs\b", "blood glucose"],
        "default_unit": "mg/dL",
    },
    {
        "name": "TSH",
        "category": "Thyroid Panel",
        "aliases": ["thyroid stimulating hormone (tsh)", "thyroid stimulating hormone", r"\btsh\b"],
        "default_unit": "uIU/mL",
    },
    {
        "name": "WBC",
        "category": "Complete Blood Count",
        "aliases": ["white blood cell", r"\bwbc\b", "total leucocyte count", r"\btlc\b"],
        "default_unit": "k/uL",
    },
    {
        "name": "Platelets",
        "category": "Complete Blood Count",
        "aliases": ["platelet count", "platelets"],
        "default_unit": "k/uL",
    },
    {
        "name": "HbA1c",
        "category": "Metabolic Panel",
        "aliases": ["hba1c", "glycated hemoglobin", r"\ba1c\b", r"\bhba1c\b", "-hba1c"],
        "default_unit": "%",
    },
    {
        "name": "Creatinine",
        "category": "Metabolic Panel",
        "aliases": ["serum creatinine", "creatinine"],
        "default_unit": "mg/dL",
    },
    {
        "name": "Vitamin B12",
        "category": "Vitamins",
        "aliases": ["vitamin b12", r"\bb12\b", "cyanocobalamin"],
        "default_unit": "pg/mL",
    },
]

# Regex patterns for parsing laboratory report formats
_RESULT_PATTERN = re.compile(
    r"(?:Result|Value|Observed|Finding)[ \t]*:[ \t]*([0-9]+(?:\.[0-9]+)?)(?:[ \t]+([a-zA-Z/%μuIU]+(?:[ \t]+[a-zA-Z/%]+)?))?",
    re.IGNORECASE,
)
_RANGE_PATTERN = re.compile(
    r"(?:Reference\s*range|Normal\s*range|Reference|Biological\s*Ref\s*Interval)[ \t]*:[ \t]*([^\n\r]+)",
    re.IGNORECASE,
)
_FLAG_PATTERN = re.compile(
    r"(?:Flag|Status|Interpretation|[-–—])[ \t]*(LOW|HIGH|NORMAL|ABNORMAL|CRITICAL)",
    re.IGNORECASE,
)
# A flag on a LATER line only counts when it is labelled ("Flag: LOW"); a bare "-low" belongs to its own line.
_LABELLED_FLAG_PATTERN = re.compile(
    r"^[ \t]*(?:Flag|Status|Interpretation)[ \t]*:[ \t]*(LOW|HIGH|NORMAL|ABNORMAL|CRITICAL)",
    re.IGNORECASE | re.MULTILINE,
)

# Inline pattern: e.g. ": 14.0 g/dL" or " 94 mg/dL"
_INLINE_MEASUREMENT_PATTERN = re.compile(
    r"([0-9]+(?:\.[0-9]+)?)[ \t]*([a-zA-Z/%μuIU]+(?:/[a-zA-Z]+)?)",
    re.IGNORECASE,
)

# Generic measurement pattern for table rows and structured lines (US-16)
_GENERIC_ROW_PATTERN = re.compile(
    r"^\s*[-*•]?\s*([A-Za-z][A-Za-z0-9 \t,\-_()]{2,32}?)\s*[:=\t\s]\s*([0-9]+(?:\.[0-9]+)?)[ \t]*([a-zA-Z/%μuIU]+(?:/[a-zA-Z]+)?)\b(?:[ \t]*([0-9.<>\-–— \t]+(?:[ \t]*[a-zA-Z/%μuIU]+)?))?(?:[ \t]*[-–—]?[ \t]*(LOW|HIGH|NORMAL|ABNORMAL|CRITICAL|low|high|normal))?",
    re.MULTILINE | re.IGNORECASE,
)


def _extract_legacy(
    chunk_text: str,
    chunk_id: str = "",
    report_id: str = "",
    page_number: int = 1,
    date: str | None = None,
) -> list[dict[str, Any]]:
    """Name-then-value rows and the generic "name: value unit" fallback (the original extractor)."""
    entities: list[dict[str, Any]] = []
    text_lower = chunk_text.lower()
    extracted_test_names: set[str] = set()

    # 1. Search for canonical tests
    for test_def in CANONICAL_TESTS:
        matched_alias = False
        matched_start = -1
        matched_len = 0

        for alias in test_def["aliases"]:
            if alias.startswith(r"\b") or r"\s*" in alias:
                m = re.search(alias, text_lower)
                if m:
                    matched_alias = True
                    matched_start = m.start()
                    matched_len = m.end() - m.start()
                    break
            else:
                pos = text_lower.find(alias)
                if pos != -1:
                    matched_alias = True
                    matched_start = pos
                    matched_len = len(alias)
                    break

        if not matched_alias:
            continue

        # Found test mention. Scope search to content AFTER the test name
        # to prevent digits in test names (e.g. '1' in 'HbA1c', '12' in 'B12')
        # from being erroneously parsed as the measurement value!
        content_after = chunk_text[matched_start + matched_len :]
        next_boundary = re.search(r"\n\s*\n", content_after)
        if next_boundary and next_boundary.start() > 10:
            sub = content_after[: next_boundary.start()]
        else:
            # Limit scope to current line or immediate block
            sub = content_after[:150]

        result_match = _RESULT_PATTERN.search(sub)
        range_match = _RANGE_PATTERN.search(sub)
        first_line = sub.split("\n")[0]
        flag_match = _FLAG_PATTERN.search(first_line) or _LABELLED_FLAG_PATTERN.search(sub)

        value: float | None = None
        unit: str = test_def["default_unit"]
        ref_range: str | None = None
        flag: str = "NORMAL"
        flag_basis = "none"

        if result_match:
            try:
                value = float(result_match.group(1))
            except (ValueError, TypeError):
                value = None
            if result_match.group(2):
                unit = result_match.group(2).strip()

        # If no "Result:" keyword, inspect inline numbers following the test name
        if value is None:
            inline_match = _INLINE_MEASUREMENT_PATTERN.search(first_line) or _INLINE_MEASUREMENT_PATTERN.search(sub)
            if inline_match:
                try:
                    value = float(inline_match.group(1))
                    if inline_match.group(2):
                        u_str = inline_match.group(2).strip()
                        if any(c in u_str.lower() for c in ["g", "l", "m", "u", "%", "k"]):
                            unit = u_str
                except (ValueError, TypeError):
                    value = None

        if range_match:
            ref_range = range_match.group(1).strip()

        if flag_match:
            flag = flag_match.group(1).upper()
            flag_basis = "printed"
        elif ref_range and value is not None:
            inferred = _infer_flag_opt(value, ref_range)
            if inferred is not None:
                flag, flag_basis = inferred, "range"
        elif re.search(r"\b(low|high|abnormal|critical)\b", first_line, re.IGNORECASE):
            fm = re.search(r"\b(low|high|abnormal|critical)\b", first_line, re.IGNORECASE)
            if fm:
                flag = fm.group(1).upper()
                flag_basis = "printed"

        if value is not None:
            snippet = chunk_text.strip()
            if len(snippet) > 160:
                snippet = snippet[:157] + "..."

            entities.append({
                "test_name": test_def["name"],
                "category": test_def["category"],
                "value": value,
                "unit": unit,
                "reference_range": ref_range,
                "flag": flag,
                "flag_basis": flag_basis,
                "chunk_id": chunk_id,
                "report_id": report_id,
                "page_number": page_number,
                "date": date or "Unknown",
                "evidence_snippet": snippet,
            })
            extracted_test_names.add(test_def["name"].lower())

    # 2. Generic measurement fallback for table rows and structured observation lines (US-16)
    for match in _GENERIC_ROW_PATTERN.finditer(chunk_text):
        raw_name = match.group(1).strip().strip("-: ")
        low_name = raw_name.lower()

        # Filter out common non-test header words
        clean_key = re.sub(r"[^a-z0-9]", "", low_name)
        if clean_key in {"result", "results", "value", "values", "range"}:
            continue
        if _has_bad_word(low_name):
            continue
        if any(re.sub(r"[^a-z0-9]", "", canon) == clean_key or re.sub(r"[^a-z0-9]", "", canon) in clean_key for canon in extracted_test_names):
            continue

        try:
            val = float(match.group(2))
        except (ValueError, TypeError):
            continue

        unit = match.group(3).strip()
        ref_r = match.group(4).strip() if match.group(4) else None
        if ref_r and not re.search(r"\d", ref_r):
            ref_r = None  # a reference range always contains a number; trailing words are not a range
        flag_str = match.group(5).upper() if match.group(5) else "NORMAL"
        generic_basis = "printed" if match.group(5) else "none"
        if ref_r and not match.group(5):
            inferred = _infer_flag_opt(val, ref_r)
            if inferred is not None:
                flag_str, generic_basis = inferred, "range"

        entities.append({
            "test_name": raw_name.title(),
            "category": "Diagnostic Measurement",
            "value": val,
            "unit": unit,
            "reference_range": ref_r,
            "flag": flag_str,
            "flag_basis": generic_basis,
            "chunk_id": chunk_id,
            "report_id": report_id,
            "page_number": page_number,
            "date": date or "Unknown",
            "evidence_snippet": match.group(0).strip(),
        })
        extracted_test_names.add(low_name)

    return entities


def _infer_flag_opt(value: float, ref_range: str) -> str | None:
    """LOW, HIGH or NORMAL from the numeric bounds in a printed range, or None when the range has no usable bound."""
    # Pattern: "12.0 - 15.5 g/dL" or "< 200 mg/dL" or "> 40 mg/dL"
    bound_match = re.search(r"([0-9]+(?:\.[0-9]+)?)\s*(?:[-–—]|\bto\b)\s*([0-9]+(?:\.[0-9]+)?)", ref_range, re.IGNORECASE)
    if bound_match:
        try:
            low = float(bound_match.group(1))
            high = float(bound_match.group(2))
            if value < low:
                return "LOW"
            if value > high:
                return "HIGH"
            return "NORMAL"
        except ValueError:
            pass

    lt_match = re.search(r"(?:[<≤]|\b(?:below|under)\b)\s*=?\s*([0-9]+(?:\.[0-9]+)?)", ref_range, re.IGNORECASE)
    if lt_match:
        try:
            limit = float(lt_match.group(1))
            return "HIGH" if value >= limit else "NORMAL"
        except ValueError:
            pass

    gt_match = re.search(r"(?:[>≥]|\b(?:above|over)\b)\s*=?\s*([0-9]+(?:\.[0-9]+)?)", ref_range, re.IGNORECASE)
    if gt_match:
        try:
            limit = float(gt_match.group(1))
            return "LOW" if value < limit else "NORMAL"
        except ValueError:
            pass

    return None


def _infer_flag(value: float, ref_range: str) -> str:
    """Infer NORMAL, LOW, or HIGH based on numeric bounds in reference range."""
    return _infer_flag_opt(value, ref_range) or "NORMAL"


# ======================================================================================================
# Layout-independent entry parser
# ======================================================================================================
# The original extractor above reads "name ... Result: value unit" blocks and "name: value unit" rows. Laboratories
# also print one entry per line with a bracketed range ("Hb 13.8 g/dL (Ref: 12.0 - 15.5) H"), compact columns, and
# tables that a PDF reader returns one cell per line. `_extract_blocks` segments a passage into entries by looking
# at what each line *is* (see `app.ingestion.entry_lines`) and reads the parts of each entry wherever they sit.
# It runs first; the original extractor then only fills in names it did not find.

from app.ingestion.entry_lines import (  # noqa: E402
    FLAG_CELL,
    RANGE_CELL,
    RANGE_TOKEN,
    UNIT_CELL,
    UNIT_TOKEN,
    VALUE_CELL,
    is_continuation_line,
    is_plausible_unit,
    label_of,
    normalise_flag,
)

_BAD_WORDS = re.compile(
    r"\b(page|date|report|patient|history|doctor|evidence|provenance|complaint|note|notes|id|scan|after|repeat|"
    r"phone|mobile|contact|dob|email|address|physician|consultant|referred|uhid|mrn|sample|specimen|tel)\b",
    re.IGNORECASE,
)


def _has_bad_word(low_name: str) -> bool:
    """Words that mark a header or identifier line (whole words only: "Uric Acid" is not an "id" line)."""
    return bool(_BAD_WORDS.search(low_name)) or "test data" in low_name


_HEAD_VALUE = re.compile(
    r"^[-*•]?\s*(?P<name>[A-Za-z][A-Za-z0-9 ,\-_()/.&']*?)\s*(?:[:=]\s*|\s+)"
    r"(?P<cmp>[<>≤≥]?\s*=?\s*)(?P<val>\d[\d,]*(?:\.\d+)?)(?=[\s%A-Za-zμ]|$)"
    r"(?:[ \t]*(?P<unit>" + UNIT_TOKEN + r"))?(?P<rest>.*)$"
)
_RANGE_AT_START = re.compile(
    r"^[\s.;,]*[(\[]?\s*(?:(?:normal\s+)?ref(?:erence)?\.?\s*(?:range|interval)?|normal\s+range)?\s*[:\-]?\s*(?P<r>" + RANGE_TOKEN.pattern + r")",
    re.IGNORECASE,
)
# A label in front of the name: "Investigation: Hemoglobin".
_NAME_LABEL = re.compile(r"^\s*(?:investigation|test\s*name|test\s*description|test|parameter|analyte)\s*[:\-]\s*(?=[A-Za-z])", re.IGNORECASE)
# The unit in brackets at the end of a name: "Hemoglobin (g/dL)".
_UNIT_IN_NAME = re.compile(r"\s*\(\s*(%|[A-Za-zμ][A-Za-z0-9μ^.*]*/[A-Za-zμ0-9^.*/]+)\s*\)\s*$")
# The range printed before the value: "Hemoglobin  12.0 - 15.5 g/dL  13.5 g/dL  L". Its first number is not the result.
_RANGE_FIRST = re.compile(
    r"^[-*•]?\s*(?P<name>[A-Za-z][A-Za-z0-9 ,\-_()/.&']*?)\s+(?P<r>" + RANGE_TOKEN.pattern + r")\s+"
    r"(?P<val>\d[\d,]*(?:\.\d+)?)(?=[\s%A-Za-zμ]|$)(?:[ \t]*(?P<unit>" + UNIT_TOKEN + r"))?(?P<rest>[^\d]*)$",
    re.IGNORECASE)
_FLAG_AT_END_WORD = re.compile(r"(?:^|[\s)\]\-–—(,])(LOW|HIGH|NORMAL|ABNORMAL|CRITICAL)\s*[)\].]*\s*$", re.IGNORECASE)
_FLAG_AT_END_LETTER = re.compile(r"(?:^|[\s)\]\-–—(])(H|L)\s*[)\].]*\s*$")


def _canonical_for(name_lower: str) -> dict | None:
    """The dictionary test whose longest alias occurs in the printed name (so "glycated hemoglobin" is HbA1c)."""
    best, best_len = None, 0
    for test_def in CANONICAL_TESTS:
        for alias in test_def["aliases"]:
            if alias.startswith(r"\b") or r"\s*" in alias:
                m = re.search(alias, name_lower)
                length = (m.end() - m.start()) if m else 0
            else:
                length = len(alias) if alias in name_lower else 0
            if length > best_len:
                best, best_len = test_def, length
    return best


def _display_name(raw: str) -> str:
    """Title-case names printed in all capitals or all lower case; keep short acronyms ("ALT", "TSH") as printed."""
    out = []
    for token in raw.split():
        core = token.strip("()")
        if core.isupper() and len(core) <= 5:
            out.append(token)
        elif core.isupper() or core.islower():
            out.append(token.capitalize() if not token.startswith("(") else "(" + core.capitalize() + token[len(core) + 1:])
        else:
            out.append(token)
    return " ".join(out)


def _clean_range(text: str) -> str | None:
    """The printed range, without a trailing flag letter that the pattern may have swallowed as a unit."""
    text = text.strip().rstrip(")]").strip().rstrip(".").strip()
    parts = text.rsplit(None, 1)
    if len(parts) == 2 and parts[1].upper() in ("H", "L", "LOW", "HIGH", "NORMAL", "ABNORMAL", "CRITICAL"):
        text = parts[0].strip()
    return text if re.search(r"\d", text) else None


def _read_tail(rest: str) -> tuple[str | None, str | None]:
    """From the text after value and unit: (printed range, printed flag)."""
    ref, flag = None, None
    m = _RANGE_AT_START.match(rest)
    tail = rest
    if m:
        ref = _clean_range(m.group("r"))
        # a flag letter that the range pattern swallowed as a unit ("75-250  L") stays available as the flag
        tail = rest[m.start("r") + len((ref or "").rstrip()):] if ref else rest[m.end():]
    fm = _FLAG_AT_END_WORD.search(tail) or _FLAG_AT_END_LETTER.search(tail)
    if fm:
        flag = normalise_flag(fm.group(1))
    elif m is None:
        fm = _FLAG_AT_END_WORD.search(rest) or _FLAG_AT_END_LETTER.search(rest)
        if fm:
            flag = normalise_flag(fm.group(1))
    return ref, flag


def _segments(lines: list[str]) -> list[dict]:
    """Group lines into entries: a head line (a name, or a whole row) plus the continuation lines under it."""
    segs: list[dict] = []
    cur: dict | None = None
    for line in lines:
        s = line.strip()
        if not s:
            cur = None
            continue
        if cur is not None and is_continuation_line(s):
            cur["cont"].append(s)
            continue
        if is_continuation_line(s):
            continue  # an orphan part (its name is in the previous passage): nothing to attach it to
        cur = {"head": s, "cont": []}
        segs.append(cur)
    return segs


def _parse_segment(seg: dict) -> dict | None:
    head, cont = seg["head"], seg["cont"]
    value_text = unit = ref = flag = None
    pipe_cells: list[str] = []
    if head.count("|") >= 2:  # a row exported as "name | value | unit | range | flag": the cells follow the name
        parts = [c.strip() for c in head.strip("| ").split("|")]
        head, pipe_cells = parts[0], [c for c in parts[1:] if c]
        seg = {"head": head, "cont": list(cont)}
    head = re.sub(r"\s*\.{3,}\s*", " ", head)  # dotted leaders between a name and its value
    head = _NAME_LABEL.sub("", head)
    first = _RANGE_FIRST.match(head)
    m = None if first else _HEAD_VALUE.match(head)
    if first:
        name = first.group("name").strip(" -:,")
        value_text = first.group("val")
        unit = (first.group("unit") or "").strip() or None
        ref = _clean_range(first.group("r"))
        tail = first.group("rest") or ""
        fm = _FLAG_AT_END_WORD.search(tail) or _FLAG_AT_END_LETTER.search(tail)
        flag = normalise_flag(fm.group(1)) if fm else None
    elif m:
        name = m.group("name").strip(" -:,")
        value_text = m.group("val")
        unit = (m.group("unit") or "").strip() or None
        ref, flag = _read_tail(m.group("rest") or "")
    else:
        name = head.strip().lstrip("-*• ").rstrip(":").strip()
        if not re.match(r"^[A-Za-z][A-Za-z0-9 ,\-_()/.&']{1,60}$", name):
            return None
    in_name = _UNIT_IN_NAME.search(name)
    if in_name:
        name = name[:in_name.start()].strip()
        unit = unit or in_name.group(1)
    cells = list(pipe_cells)
    for line in cont:
        lab = label_of(line)
        if lab:
            kind, rest = lab
            if kind == "unit":
                unit = unit or (rest.strip() or None)
                continue
            if kind == "result" and value_text is None:
                vm = re.match(
                    r"^[<>≤≥]?\s*=?\s*(?P<val>\d[\d,]*(?:\.\d+)?)(?:\s*(?P<unit>" + UNIT_TOKEN + r"))?(?P<rest>.*)$", rest)
                if vm:
                    value_text = vm.group("val")
                    unit = (vm.group("unit") or "").strip() or unit
                    r2, f2 = _read_tail(vm.group("rest") or "")
                    ref, flag = ref or r2, flag or f2
            elif kind == "range" and ref is None:
                ref = _clean_range(rest)
            elif kind == "flag" and flag is None:
                flag = normalise_flag(rest)
            continue
        cells.append(line.strip())
    # one cell per line: value, unit, range, flag in that order
    for cell in cells:
        if value_text is None and VALUE_CELL.match(cell):
            value_text = re.sub(r"^[<>≤≥=\s]+", "", cell)
        elif value_text is not None and unit is None and UNIT_CELL.match(cell) and not RANGE_CELL.match(cell):
            unit = cell
        elif ref is None and RANGE_CELL.match(cell):
            ref = _clean_range(cell)
        elif flag is None and FLAG_CELL.match(cell):
            flag = normalise_flag(cell)
    if value_text is None:
        return None
    return {"name": name, "value_text": value_text, "unit": unit, "ref": ref, "flag": flag,
            "text": "\n".join([head, *cont])}


def _extract_blocks(chunk_text: str, chunk_id: str, report_id: str, page_number: int,
                    date: str | None) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for seg in _segments(chunk_text.split("\n")):
        parsed = _parse_segment(seg)
        if parsed is None:
            continue
        name_lower = parsed["name"].lower()
        if _has_bad_word(name_lower):
            continue
        clean_key = re.sub(r"[^a-z0-9]", "", name_lower)
        if clean_key in {"result", "results", "value", "values", "range", "test", "unit", "flag", "ref", ""}:
            continue
        canonical = _canonical_for(name_lower)
        try:
            value = float(parsed["value_text"].replace(",", ""))
        except ValueError:
            continue
        unit = (parsed["unit"] or "").rstrip(".,;") or None   # "14.1 g/dL." at the end of a sentence
        if canonical is None:
            if not unit or not is_plausible_unit(unit):
                continue  # an unknown name needs a real unit, otherwise it is an identifier or a sentence
            test_name, category = _display_name(parsed["name"]), "Diagnostic Measurement"
        else:
            test_name, category = canonical["name"], canonical["category"]
            if not unit or not is_plausible_unit(unit):
                unit = canonical["default_unit"]
        ref = parsed["ref"]
        flag, basis = "NORMAL", "none"
        if parsed["flag"]:
            flag, basis = parsed["flag"], "printed"
        elif ref:
            inferred = _infer_flag_opt(value, ref)
            if inferred is not None:
                flag, basis = inferred, "range"
        snippet = parsed["text"].strip()
        out.append({
            "test_name": test_name,
            "category": category,
            "value": value,
            "unit": unit,
            "reference_range": ref,
            "flag": flag,
            "flag_basis": basis,
            "printed_name": parsed["name"],
            "value_text": parsed["value_text"],
            "chunk_id": chunk_id,
            "report_id": report_id,
            "page_number": page_number,
            "date": date or "Unknown",
            "evidence_snippet": snippet if len(snippet) <= 160 else snippet[:157] + "...",
        })
    return out


def _name_key(name: str) -> str:
    return re.sub(r"[^a-z0-9]", "", (name or "").lower())


def extract_entities_from_chunk(
    chunk_text: str,
    chunk_id: str = "",
    report_id: str = "",
    page_number: int = 1,
    date: str | None = None,
) -> list[dict[str, Any]]:
    """Extract medical observation entities from a single text chunk, whatever layout the laboratory used (US-16)."""
    blocks = _extract_blocks(chunk_text, chunk_id, report_id, page_number, date)
    covered = {_name_key(e["test_name"]) for e in blocks} | {_name_key(e["printed_name"]) for e in blocks}
    legacy = [e for e in _extract_legacy(chunk_text, chunk_id, report_id, page_number, date)
              if _name_key(e["test_name"]) not in covered]
    return blocks + legacy
