"""User-scoped retrieval that produces evidence hits.

Retrieval ALWAYS filters by the active user (plan Sections 5 and 10): the
user_id is mandatory and the request fails closed if it is missing. A passage
counts as evidence when its similarity reaches the minimum evidence score or
when it literally names what the question asks about, so that weak matches
never fabricate support for an answer while a table row that names the test
is not lost to a low embedding score.
"""

from __future__ import annotations

import re

from fastapi import HTTPException

from app.core.config import settings
from app.rag import embedder, vector_store


_MONTHS = {m: i for i, m in enumerate(
    ["january", "february", "march", "april", "may", "june", "july", "august", "september", "october", "november",
     "december"], start=1)}
_MONTH_YEAR = re.compile(
    r"\b(jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?|aug(?:ust)?|sep(?:t(?:ember)?)?|"
    r"oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)\b\.?,?\s+(?:\d{1,2}(?:st|nd|rd|th)?,?\s+)?((?:19|20)\d{2})\b",
    re.IGNORECASE)
_NUMERIC_DATE = re.compile(r"\b(\d{1,2})[/.-](\d{1,2})[/.-]((?:19|20)\d{2})\b")
CANDIDATE_FACTOR = 8      # how many candidates are fetched per wanted hit before they are filtered
CANDIDATE_CAP = 80

# Words that say what kind of question it is, not what it is about.
_GENERIC_WORDS = frozenset("""
    a about all also am an and any are as at be been between by can change changed compare compared could did difference
    do does during each ever find flag flagged for from give had has have how i if in is it its know last latest level
    levels list lists look many me mention mentions my of on or our out printed range ranges read reference report
    reported reports result results say says see shown show should tell test tests than that the their them then there
    these this those to was value values were what when where which who whose why will with within would you your
    much month year first second earlier later previous next normal high low abnormal since
    reading readings figure figures limit limits interval intervals marker mark marked lab panel dated according
    january february march april may june july august september october november december jan feb mar apr jun jul aug
    sep sept oct nov dec
""".split())
_WORD = re.compile(r"[a-z][a-z0-9'-]{2,}")
_ABBREVIATION = re.compile(r"\b(?:[A-Z][a-z]?)\b")   # Na, Ca, K: names that only their capital letters tell apart
# Names the extractor's dictionary does not hold, or holds in one spelling only.
_EXTRA_NAMES = [
    ("sodium", ["Na"]), ("potassium", ["K"]), ("calcium", ["Ca"]), ("uric acid", ["UA"]), ("alanine", ["ALT", "SGPT"]),
    ("sgpt", ["ALT"]), ("alt", ["SGPT"]), ("haemoglobin", ["Hb", "Hgb", "Hemoglobin"]), ("glucose", ["FBS", "blood sugar"]),
    ("blood sugar", ["glucose", "FBS"]), ("vit b12", ["Vitamin B12"]), ("platelet", ["PLT", "Platelets"]),
]
_LOOKUP_SHAPE = re.compile(r"\b(level|levels|value|values|reading|readings|result|results|figure|show|shows)\b", re.IGNORECASE)
STRICT_SCORE = 0.55   # a lookup of a name that no candidate prints needs this much similarity to count as evidence


def _analyte_alias_patterns() -> list[tuple[re.Pattern, list[re.Pattern]]]:
    """(does the question name this test?, the ways a report may print it), from the extractor's dictionary."""
    from app.graph.extractor import CANONICAL_TESTS

    out = []
    for test in CANONICAL_TESTS:
        pats = [re.compile(a if "\\" in a else r"\b" + re.escape(a) + r"\b", re.IGNORECASE) for a in test["aliases"]]
        pats.append(re.compile(r"\b" + re.escape(test["name"]) + r"\b", re.IGNORECASE))
        out.append((re.compile("|".join(p.pattern for p in pats), re.IGNORECASE), pats))
    return out


_ALIASES: list[tuple[re.Pattern, list[re.Pattern]]] = []


def question_terms(question: str) -> list[list[re.Pattern]]:
    """What the question asks about, as groups of patterns; a passage names a group if any pattern of it matches."""
    global _ALIASES
    if not _ALIASES:
        _ALIASES = _analyte_alias_patterns()
    text = question or ""
    groups: list[list[re.Pattern]] = []
    covered = ""
    for named, pats in _ALIASES:
        m = named.search(text)
        if m:
            groups.append(pats)
            covered += " " + m.group(0).lower()
    for name, others in _EXTRA_NAMES:
        if re.search(r"\b" + re.escape(name) + r"\b", text, re.IGNORECASE):
            pats = [re.compile(r"\b" + re.escape(name) + r"\b", re.IGNORECASE)]
            pats += [re.compile(r"\b" + re.escape(o) + r"\b", 0 if len(o) <= 3 else re.IGNORECASE) for o in others]
            groups.append(pats)
            covered += " " + name
    for name, others in _EXTRA_NAMES:
        for other in others:
            if len(other) <= 3 and re.search(r"\b" + re.escape(other) + r"\b", text):
                pats = [re.compile(r"\b" + re.escape(other) + r"\b"), re.compile(r"\b" + re.escape(name) + r"\b", re.IGNORECASE)]
                groups.append(pats)
                covered += " " + other.lower()
    for word in _ABBREVIATION.findall(text):
        if word != "I" and word.lower() not in covered and word.lower() not in _GENERIC_WORDS:
            groups.append([re.compile(r"\b" + re.escape(word) + r"\b")])
            covered += " " + word.lower()
    for word in _WORD.findall(text.lower()):
        word = word.strip("'-")
        if word.endswith("'s"):
            word = word[:-2]
        if len(word) < 3 or word in _GENERIC_WORDS or word in covered:
            continue
        groups.append([re.compile(r"\b" + re.escape(word) + r"\b", re.IGNORECASE)])
    return groups


def names_count(groups: list[list[re.Pattern]], passage: str) -> int:
    return sum(1 for pats in groups if any(p.search(passage) for p in pats))


def _month_number(name: str) -> int | None:
    return next((n for m, n in _MONTHS.items() if m.startswith(name[:3].lower())), None)


def date_hints(text: str) -> set[tuple[int, int]]:
    """(year, month) pairs a question names, e.g. "in the March 2024 report" -> {(2024, 3)}."""
    out: set[tuple[int, int]] = set()
    for m in _MONTH_YEAR.finditer(text or ""):
        month = _month_number(m.group(1))
        if month:
            out.add((int(m.group(2)), month))
    return out


def report_year_month(printed: str | None) -> tuple[int, int] | None:
    """(year, month) of a printed report date such as "8 March 2024" or "08/03/2024" (day first), else None."""
    if not printed:
        return None
    hints = date_hints(str(printed))
    if hints:
        return next(iter(hints))
    m = _NUMERIC_DATE.search(str(printed))
    if m and 1 <= int(m.group(2)) <= 12:
        return int(m.group(3)), int(m.group(2))
    return None


def select_evidence(hits: list[dict], question: str, k: int, min_score: float) -> list[dict]:
    """Choose the evidence among similarity-ranked candidates.

    1. A candidate is kept if it reaches the minimum score, or if it is among those naming the most of what the
       question asks about. Nothing else is kept, so an unrelated passage still cannot pass. A lookup of something
       that no candidate names ("What were my ferritin levels?") needs a stricter score, because the passages of
       other analytes look alike to the embedding.
    2. If the question names a month and a year, candidates of reports with another date are set aside first: the
       passages of one test look alike in every visit, so the embedding alone cannot tell the visits apart. If no
       report has that date, nothing is set aside.
    3. Passages that name more of the question come first. A question that names two dates gets its places shared
       between them, because a change needs both values.
    """
    groups = question_terms(question)
    named = {id(h): names_count(groups, h.get("document") or "") for h in hits}
    best = max(named.values(), default=0)
    if best == 0 and groups and _LOOKUP_SHAPE.search(question or ""):
        min_score = max(min_score, STRICT_SCORE)   # it asks for a named thing that no passage prints
    kept = [h for h in hits if h["score"] >= min_score or (best > 0 and named[id(h)] == best)]

    wanted = date_hints(question)
    on_date: dict[tuple[int, int], list[dict]] = {}
    if wanted:
        for h in kept:
            ym = report_year_month(h["metadata"].get("report_date"))
            if ym in wanted:
                on_date.setdefault(ym, []).append(h)
        if on_date:
            kept = [h for rows in on_date.values() for h in rows]

    def rank(h: dict) -> tuple:
        return (-named[id(h)], -h["score"])

    if len(on_date) >= 2:
        queues = [sorted(rows, key=rank) for _, rows in sorted(on_date.items())]
        shared: list[dict] = []
        while len(shared) < k and any(queues):
            for q in queues:
                if q and len(shared) < k:
                    shared.append(q.pop(0))
        return shared
    return sorted(kept, key=rank)[:k]


def retrieve(
    user_id: str, question: str, top_k: int | None = None, report_id: str | None = None
) -> list[dict]:
    """Return evidence hits for a question, restricted to one user.

    Each hit carries chunk text plus the report-level metadata needed to
    build a citation card.
    """
    if not user_id:
        # Fail closed: an answer request must never proceed unfiltered.
        raise HTTPException(status_code=400, detail="User scope is required for retrieval.")

    k = top_k or settings.top_k_results
    query_vector = embedder.embed_query(question)
    hits = vector_store.query_user_chunks(
        user_id=user_id, query_vector=query_vector, top_k=min(k * CANDIDATE_FACTOR, CANDIDATE_CAP), report_id=report_id
    )
    kept = select_evidence(hits, question, k, settings.min_evidence_score)

    # Enrich with report-level citation info from SQLite.
    from app.core.database import get_db

    report_ids = {hit["metadata"].get("report_id") for hit in kept}
    report_info: dict[str, dict] = {}
    with get_db() as db:
        for report_id in report_ids:
            row = db.execute(
                "SELECT id, original_filename, report_date FROM reports WHERE id = ?",
                (report_id,),
            ).fetchone()
            if row:
                report_info[report_id] = dict(row)

    for hit in kept:
        info = report_info.get(hit["metadata"].get("report_id"), {})
        hit["report_filename"] = info.get("original_filename", "unknown report")
        hit["report_date"] = info.get("report_date")

    return kept
