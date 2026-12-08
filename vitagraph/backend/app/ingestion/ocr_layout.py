"""Turn the detection boxes of an OCR engine into readable lines, and repair the spacing it loses.

An OCR engine reports boxes in the order it finds them, so the cells of a table row or the two columns of a page arrive
interleaved, and a value ends up next to the wrong test. The boxes carry the geometry to undo that: a slight skew is
removed, boxes at one height become one row, and a page with two text columns is read column by column.

The spacing repair only ever inserts spaces and fixes the letter "l" for "I" in one unit. It never changes a digit.
"""

from __future__ import annotations

import math
import re
from statistics import median

# Two text columns: most rows hold exactly two cells that both start with words, on either side of the middle.
_COLUMN_BAND = (0.35, 0.65)

_LABEL_WORDS = {
    "referencerange": "Reference range", "referenceinterval": "Reference interval", "normalrange": "Normal range",
    "collectiondate": "Collection Date", "reportdate": "Report Date", "reportid": "Report ID", "patientid": "Patient ID",
    "dateofbirth": "Date of Birth",
}
_LABEL_RE = re.compile("|".join(_LABEL_WORDS), re.IGNORECASE)
_MONTHS = "January|February|March|April|May|June|July|August|September|October|November|December"
_UNITS = r"(?:g/dL|mg/dL|ng/mL|pg/mL|uIU/mL|k/uL|mmol/L|umol/L|nmol/L|U/L|mEq/L)"
_NUMBER = r"\d+(?:\.\d+)?"


def repair_spacing(text: str) -> str:
    """Spaces that blur removes ("Result:17ng/mL" -> "Result: 17 ng/mL"). Digits and their order are never touched."""
    out = []
    for line in text.split("\n"):
        s = _LABEL_RE.sub(lambda m: _LABEL_WORDS[m.group(0).lower()], line)
        s = re.sub(r"(?<![A-Za-z])u[l1|]U/", "uIU/", s)                                   # the only character that is replaced
        s = re.sub(r"(?<=[A-Za-z.)]):(?=\S)", ": ", s)                         # after a label
        s = re.sub(rf"(\d)({_MONTHS})(?![a-z])", r"\1 \2", s)                         # 8April2023
        s = re.sub(rf"\b({_MONTHS})(\d{{4}})\b", r"\1 \2", s)
        s = re.sub(rf"({_NUMBER})\s?-\s?({_NUMBER})(?={_UNITS})", r"\1 - \2 ", s)   # 30-100ng/mL
        s = re.sub(rf"({_UNITS})(?=[\d(<>])", r"\1 ", s)                       # ng/mL200-900, ng/mL(Ref
        s = re.sub(rf"({_NUMBER})(?={_UNITS}\b)", r"\1 ", s)                   # 17ng/mL
        s = re.sub(r"(?<=[a-z]{3})(?=[A-Z][a-z])", " ", s)                     # ThyroidStimulatingHormone
        s = re.sub(r"(?<=[a-z]{3})(?=[A-Z]\d)", " ", s)                        # VitaminB12
        s = re.sub(r"(?<=[A-Z]{3})(?=[A-Z][a-z])", " ", s)                     # LDLCholesterol
        s = re.sub(r"(?<=[A-Z]{3})(?=\d)", " ", s)                             # TSH3.9
        s = re.sub(r"\bVit(?=[A-Z]\d|D\b)", "Vit ", s)                         # VitB12
        s = re.sub(r"\b(B12|A1c)(?=\d)", r"\1 ", s)                            # B12279
        s = re.sub(r",(?=[A-Z0-9])", ", ", s)                                  # D,25-Hydroxy
        out.append(s)
    return "\n".join(out)


def _skew_of(boxes: list[dict]) -> float:
    angles = []
    for b in boxes:
        if b["x1"] - b["x0"] > 3 * b["h"]:
            (ax, ay), (bx, by) = b["poly"][0], b["poly"][1]
            if bx != ax:
                angles.append(math.atan2(by - ay, bx - ax))
    return median(angles) if angles else 0.0


def _rows(boxes: list[dict]) -> list[list[dict]]:
    if not boxes:
        return []
    tall = median(b["h"] for b in boxes)
    rows: list[list[dict]] = []
    for b in sorted(boxes, key=lambda b: b["y"]):
        if rows and abs(b["y"] - median(x["y"] for x in rows[-1])) < 0.55 * tall:
            rows[-1].append(b)
        else:
            rows.append([b])
    for r in rows:
        r.sort(key=lambda b: b["x0"])
    return rows


def _column_split(rows: list[list[dict]], width: float) -> float | None:
    """The x position between two text columns, or None for a page read as one block."""
    low, high = _COLUMN_BAND[0] * width, _COLUMN_BAND[1] * width
    pairs = [r for r in rows if len(r) == 2 and r[0]["x1"] < r[1]["x0"] and low <= r[1]["x0"] <= high]
    wider = [r for r in rows if len(r) >= 3]
    if len(pairs) < 4 or len(pairs) <= len(wider):
        return None
    worded = sum(1 for r in pairs if re.match(r"\s*[A-Za-z]{2}", r[1]["text"]))
    if worded < 0.7 * len(pairs):
        return None   # "Name   value" rows of a two-cell table are one block, not two columns
    return median(r[1]["x0"] for r in pairs) - 1


def assemble(result: list, width: float) -> str:
    """Readable text from RapidOCR lines [[polygon, text, score], ...]: rows, then columns, in reading order."""
    boxes: list[dict] = []
    for line in result or []:
        if len(line) < 2 or not line[1]:
            continue
        poly = [(float(p[0]), float(p[1])) for p in line[0]]
        xs, ys = [p[0] for p in poly], [p[1] for p in poly]
        boxes.append({"poly": poly, "text": str(line[1]), "x0": min(xs), "x1": max(xs), "h": max(ys) - min(ys),
                      "xc": sum(xs) / len(xs), "yc": sum(ys) / len(ys)})
    if not boxes:
        return ""
    tilt = math.tan(_skew_of(boxes))
    for b in boxes:
        b["y"] = b["yc"] - b["xc"] * tilt
    rows = _rows(boxes)
    split = _column_split(rows, width)
    if split is None:
        return "\n".join(" ".join(b["text"] for b in r) for r in rows)
    # Two columns: a box across the split (a heading) closes the block above it; each block is read left, then right.
    lines: list[str] = []
    left: list[str] = []
    right: list[str] = []

    def flush() -> None:
        lines.extend(left)
        lines.extend(right)
        left.clear()
        right.clear()

    for r in rows:
        if any(b["x0"] < split < b["x1"] for b in r):
            flush()
            lines.append(" ".join(b["text"] for b in r))
            continue
        cells_left = [b["text"] for b in r if b["x1"] <= split]
        cells_right = [b["text"] for b in r if b["x0"] >= split]
        if cells_left:
            left.append(" ".join(cells_left))
        if cells_right:
            right.append(" ".join(cells_right))
    flush()
    return "\n".join(lines)
