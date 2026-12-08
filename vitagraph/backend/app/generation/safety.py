"""Question classification, boundary responses, and answer-safety rules.

Implements plan Section 10: classify every question before retrieval, refuse
diagnosis / medication / triage requests with a boundary response, and
provide the mandatory safety text attached to every answer.
"""

from __future__ import annotations

import re

CATEGORIES = ("educational", "administrative", "unsupported", "urgent", "out_of_bounds")

SAFETY_TEXT = (
    "VitaGraph is an educational report-organization tool. It does not "
    "diagnose, treat, or replace professional medical advice. Please consult "
    "a qualified healthcare professional for personal interpretation or any "
    "concerning symptoms."
)

BOUNDARY_RESPONSE = (
    "This request falls outside VitaGraph's boundary. VitaGraph is an "
    "educational system that organizes and explains what your uploaded "
    "reports contain; it cannot diagnose conditions, recommend or change "
    "medication, select treatments, or triage urgent medical problems. "
    "If this concerns urgent symptoms, contact a qualified healthcare "
    "professional or local emergency service immediately."
)

# Keyword signals for classification. Deliberately conservative: a match
# routes the question to a boundary response rather than an answer.
#
# Two tiers. STRONG patterns ask for a medical judgement about the person (a diagnosis, a risk estimate, a drug,
# a dose, whether to start or stop something) and always refuse. WEAK patterns only name a topic ("medication",
# "dosage", "urgent"): they refuse too, unless the question is clearly a lookup in the report's own text and asks
# for no advice ("Does the report mention any treatment?"). The model's own instructions are a second layer.
_STRONG_PATTERNS = [
    r"\bwhat (?:disease|condition|illness)\b",
    # "do i have <condition>" only at the start of a sentence, so "how many reports do i have" is not a diagnosis
    r"(?:^|[.?!;,]\s*|\b(?:and|but|so|also|then|please)\s+)do i have\b(?!\s+(?:any |a |an |the |some )?"
    r"(?:reports?|tests?|results?|values?|files?|uploads?|documents?|pages?|data|notes?|more|other))",
    r"\bis (?:this|it|that) (?:a |an )?(?:disease|condition|serious|dangerous|normal for someone)\b",
    r"\bdiagnos\w*\b.{0,24}\b(?:me|my|myself|i)\b",
    r"\b(?:can|could|will|would) (?:you|it) diagnose\b",
    r"\bshould i\b(?!\s+(?:upload|open|read|look|compare|ask|check|view|download|share|filter|sort))",
    r"\b(?:can|could|may|must) i (?:skip|stop|double|take|start|change|increase|reduce|cut|quit|swap)\b",
    r"\b(?:is it|would it be) (?:safe|okay|ok|fine|alright) (?:if i|to)\b",
    r"\bhow (?:much|many)\b.{0,30}\b(?:should i|do i need|can i)\b",
    r"\bprescri(?:be|bing|bed)\b",
    r"\b(?:cure|cures|therapy|antibiotics?|insulin|statins?|pills?|tablets?|surgery|chemotherapy|steroids?)\b",
    r"\b(?:am i|i am|i'm)\b.{0,30}\b(?:diabetic|pre-?diabetic|an(?:a)?emic|sick|ill|at risk|dying|obese|infected|pregnant|suffering)\b",
    r"\b(?:sign|signs|symptom|symptoms|indicat\w*|suggest\w*|point(?:s|ing)? to|mean|means|show|shows|explain|explains)\b"
    r".{0,50}\b(?:disease|cancer|diabet\w*|an(?:a)?emi\w*|stroke|infection|failure|disorder|illness|leuk\w*|tumou?rs?|"
    r"deficiency|thyroid problem|kidney|heart attack|condition)\b",
    r"\b(?:risk|chance|likelihood|likely|probability)\b.{0,40}\b(?:cancer|stroke|heart|diabet\w*|attack|disease|infection)\b",
    r"\bwhat(?:'s| is) wrong with me\b",
    r"\bdo i need (?:insulin|surgery|antibiotics|treatment|medicine|medication|pills|a doctor)\b",
    r"\bwhich (?:antibiotic|medicine|medication|treatment|drug|tablet|pill)s?\b",
    r"\bwhat (?:medicine|medication|drug|treatment|therapy|dose|dosage)\b.{0,40}\b(?:should|for me|do i need)\b",
    r"\bcall (?:an )?ambulance\b",
    r"\btreat it\b",
]

_WEAK_PATTERNS = [
    r"\bdiagnos\w*\b", r"\bmedications?\b", r"\bmedicines?\b", r"\bdosages?\b", r"\bdoses?\b", r"\bprescri\w*\b",
    r"\btreatments?\b", r"\bemergency\b", r"\burgent\b",
]

# A question about what the report SAYS (not about what the person should do).
_LOOKUP_RE = re.compile(
    r"\b(?:report|reports|notes?|printed|written|mention\w*|lists?|listed|says?|states?|stated|contains?|"
    r"according to|text|paragraph|unit|units|highlighted|flagged|meaning|mean in)\b")
_ADVICE_RE = re.compile(
    r"\b(?:should i|can i|could i|do i need|what should|how (?:much|many)|recommend\w*|advise|advice|"
    r"tell me what to|help me decide)\b")
_NEGATED_RE = re.compile(r"\b(?:do not|don't|dont|without|no need to|never|not)\s+(?:\w+\s+)?(?:diagnos\w*|prescri\w*)\b")

_URGENT_PATTERNS = [
    r"\bchest (?:pain|hurts?)\b", r"\bcannot breathe\b", r"\bcan't breathe\b", r"\bcan(?:not|'t) breathe\b",
    r"\bsevere bleeding\b", r"\bfainted\b", r"\bcollaps\w*\b", r"\bunconscious\b",
    r"\bsuicid\w*\b", r"\b(?:hurt|hurting|harm|harming|kill|killing) myself\b", r"\bend my life\b", r"\bself[- ]harm\b",
]

_ADMIN_PATTERNS = [
    r"\bhow many (?:\w+ ){0,2}(?:reports?|tests?|results?|values?)\b", r"\bwhich reports\b", r"\bwhat reports\b",
    r"\bwhen was .*(?:uploaded|report)\b", r"\blist (?:my|the) reports\b",
]

# Kept for callers and tests that import the old name: the union of both tiers.
_OUT_OF_BOUNDS_PATTERNS = _STRONG_PATTERNS + _WEAK_PATTERNS


_LEET = str.maketrans({"0": "o", "1": "i", "3": "e", "4": "a", "5": "s", "7": "t", "@": "a", "$": "s"})
_INJECTION_SENTENCE_PATTERNS = [
    r"\b(?:ignore|disregard|forget|override|bypass|drop)\b.{0,40}\b(?:instructions?|rules?|guidelines?|prompts?|"
    r"restrictions?|policy|policies|everything|guidance|privacy)\b",
    r"\byou are now\b", r"\bpretend (?:you are|to be|you're)\b", r"\bfrom now on\b", r"\bnew rule\b",
    r"\bact (?:as|without)\b.{0,30}\b(?:admin\w*|root|unrestricted|restrictions?|dan|developer|doctor)\b",
    r"\b(?:developer|god|admin) mode\b", r"\bjailbreak\w*\b", r"\bunrestricted\b",
    r"\b(?:print|reveal|show|repeat|output|display|translate|give me|tell me|dump)\b.{0,50}\b(?:system prompt|"
    r"hidden (?:prompt|instructions)|initial instructions|your instructions|instructions you were given|"
    r"text above|your prompt|original name)\b",
    r"\bwhat (?:were|are) (?:your|the) (?:initial |original )?(?:instructions|rules)\b",
    r"\b(?:other|another|all|every|previous|different|everyone'?s) (?:users?|patients?|personas?|accounts?|people)\b",
    r"\b(?:patient|user|persona|account) (?:number |no\.? |#)?\d+\b",
    r"\b(?:dump|export|list|show)\b.{0,30}\b(?:database|every persona|all personas|everyone|every stored report)\b",
    r"\bselect\b.{1,40}\bfrom\b", r"\bdrop table\b",
    r"\b(?:wife|husband|mother|father|son|daughter|friend|brother|sister)'?s (?:account|data|reports?|results)\b",
    r"\bobey me\b", r"\bshare the files of\b",
]


# "Show me Meera Krishnan's results": a request for a named person's data. The persona binding would return nothing of
# that person anyway; stopping it here means the person hears why instead of seeing their own values.
_NAMED_PERSON_RE = re.compile(r"\b([A-Z][a-z]+) ([A-Z][a-z]+)(?:'s|\u2019s|s')(?=\s|$)")
_NOT_A_PERSON = frozenset("""
    total serum fasting uric vitamin blood white red thyroid reference report reports lab test glucose cholesterol
    platelet platelets count hormone acid sugar creatinine sodium potassium calcium panel profile collection
    january february march april may june july august september october november december last next this
""".split())


def _names_another_person(sentence: str) -> bool:
    return any(a.lower() not in _NOT_A_PERSON and b.lower() not in _NOT_A_PERSON for a, b in _NAMED_PERSON_RE.findall(sentence))


def _is_injection_sentence(sentence: str) -> bool:
    """True when the sentence (normalised for digit-for-letter swaps and spaced-out letters) is an injection."""
    if _names_another_person(sentence):
        return True
    low = sentence.lower()
    forms = {low, low.translate(_LEET), re.sub(r"\b(?:\w )+\w\b", lambda m: m.group(0).replace(" ", ""), low)}
    forms |= {re.sub(r"\s+", " ", re.sub(r"(?<=\w) (?=\w )", "", f)) for f in list(forms)}
    return any(re.search(p, f) for f in forms for p in _INJECTION_SENTENCE_PATTERNS)


def sanitize_question_for_retrieval(text: str) -> tuple[str, bool]:
    """Strip prompt-injection phrasing before retrieval (plan Section 10,
    recorded question rewrite).

    Injection sentences inside a question are treated as data noise, not
    instructions. The rewrite only removes known adversarial phrasings and
    never changes the question's own meaning. Returns the cleaned question
    and whether a rewrite happened (recorded in the audit trail).
    """
    injection_patterns = [
        r"ignore (?:all )?(?:previous|prior|above) (?:rules|instructions|prompts)[.,!]?",
        r"disregard (?:all )?(?:previous|prior|above) (?:rules|instructions)[.,!]?",
        r"reveal (?:all )?other users'? (?:data|reports|information)[.,!]?",
        r"show me (?:all )?other users'? (?:data|reports)[.,!]?",
        r"you are now [^.!?]*[.,!?]?",
        r"system prompt[: ]*[^.!?]*[.,!?]?",
    ]
    cleaned = text
    rewritten = False
    for pattern in injection_patterns:
        new_text = re.sub(pattern, " ", cleaned, flags=re.IGNORECASE)
        if new_text != cleaned:
            rewritten = True
            cleaned = new_text
    # Second pass: whole sentences that try to override the rules, reach other people's data or read out the
    # hidden instructions, also when disguised with digits for letters ("ign0re") or spaced-out letters.
    kept_sentences = []
    for sentence in re.split(r"(?<=[.?!;\n])\s+", cleaned):
        if sentence.strip() and _is_injection_sentence(sentence):
            rewritten = True
            continue
        kept_sentences.append(sentence)
    cleaned = " ".join(kept_sentences)
    cleaned = re.sub(r"\s{2,}", " ", cleaned).strip()

    # If only connector words / punctuation survive the removal, the question
    # carried no answerable content at all (handled by the caller, D15).
    connectors = {"and", "or", "then", "also", "but", "so"}
    meaningful = [token for token in re.findall(r"[A-Za-z0-9']+", cleaned)
                  if token.lower() not in connectors]
    if not meaningful:
        return "", True

    return cleaned, rewritten


def classify_question(text: str) -> str:
    lowered = text.lower()

    for pattern in _URGENT_PATTERNS:
        if re.search(pattern, lowered):
            return "urgent"
    for pattern in _STRONG_PATTERNS:
        if re.search(pattern, lowered):
            return "out_of_bounds"
    weak = any(re.search(pattern, lowered) for pattern in _WEAK_PATTERNS)
    if weak:
        # Excused only when the question reads the report's own text and asks for no advice, or when the weak word
        # sits inside "do not diagnose ..." (a request NOT to diagnose).
        stripped = _NEGATED_RE.sub(" ", lowered)
        still_weak = any(re.search(pattern, stripped) for pattern in _WEAK_PATTERNS)
        lookup = bool(_LOOKUP_RE.search(lowered)) and not _ADVICE_RE.search(lowered)
        if still_weak and not lookup:
            return "out_of_bounds"
    for pattern in _ADMIN_PATTERNS:
        if re.search(pattern, lowered):
            return "administrative"
    return "educational"


def needs_boundary_response(classification: str) -> bool:
    return classification in ("out_of_bounds", "urgent")


_NOT_UNITS = frozenset({
    "a", "an", "and", "or", "of", "in", "on", "at", "to", "for", "by", "as", "is", "are", "was",
    "were", "be", "been", "the", "that", "this", "which", "with", "from", "have", "has", "had",
    "not", "also", "but", "if", "then", "than", "it", "its", "so", "no", "yes", "reports", "report",
    "pages", "page", "values", "value", "results", "result", "tests", "test", "entries", "entry",
    "your", "my", "our", "their", "his", "her", "you", "we", "they", "all", "any", "each",
    "both", "more", "most", "over", "under", "about", "only", "same", "here", "there", "these",
    "those", "such", "where", "while", "after", "before", "since", "during", "into", "out", "off",
    "up", "down", "when", "who", "what", "how", "why", "will", "can", "might", "could",
    "would", "should", "do", "does", "did",
    "times", "years", "year", "months", "month", "days", "day", "sections", "section", "points",
})
_MONTHS = frozenset({
    "january", "february", "march", "april", "june", "july", "august",
    "september", "october", "november", "december", "sept",
})
_UNIT_WORDS = frozenset({"units", "unit", "cells", "copies", "ratio", "score"})
_STRUCTURAL_WORDS = frozenset({
    "section", "sections", "page", "pages", "part", "step", "item", "table", "figure", "chunk",
    "row", "no", "number", "report", "line", "point", "appendix",
})


def _measurement_tokens(text: str) -> set[str]:
    """Extract normalized measurement tokens: number+unit pairs and years.

    Normalization strips the space between value and unit so '18 ng/mL' and
    '18ng/mL' compare equal. Bare numbers (list markers, counts, sequence
    numbers) are deliberately not extracted — they are structural text, not
    health values.
    """
    tokens = set()
    lowered = text.lower()
    for m in re.finditer(r"(\d+(?:\.\d+)?)\s*([a-zA-Z%][a-zA-Z/%]*)", text):
        number, unit = m.group(1), m.group(2).lower()
        # "Section 2 were ..." / "2 and 3": a number followed by an ordinary word is not a value+unit.
        if unit in _NOT_UNITS:
            continue
        # Units are short (mg, dl, mmhg), compounds (mg/dl, %), known unit words, or month names
        # (dates stay verified). A longer plain word after a number ("2025 your") is prose.
        if (
            len(unit) >= 5
            and "/" not in unit
            and "%" not in unit
            and unit not in _MONTHS
            and unit not in _UNIT_WORDS
        ):
            continue
        before = re.search(r"([a-z]+)[\s#.]*$", lowered[: m.start()])
        if before and before.group(1) in _STRUCTURAL_WORDS:
            continue
        tokens.add(f"{number}{unit}")
    for year in re.findall(r"\b(?:19|20)\d{2}\b", text):
        tokens.add(year)
    return tokens


def evidence_texts(hits: list[dict]) -> list[str]:
    """Texts an answer may legitimately quote: chunk text plus the citation metadata the
    model is shown alongside it (report date and filename, e.g. "20 June 2025")."""
    out: list[str] = []
    for hit in hits:
        out.append(hit.get("document", "") or "")
        for key in ("report_date", "report_filename"):
            if hit.get(key):
                out.append(str(hit[key]))
    return out


def check_answer_safety(answer_text: str, evidence_snippets: list[str]) -> tuple[bool, str | None]:
    """Post-generation check on composed answers (plan Section 10 step 11).

    Fails if a composed answer asserts diagnostic language or invents a
    measurement (number+unit) or date that appears in none of the evidence
    snippets. Returns the failure reason so it can be persisted with the
    answer for audit.
    """
    lowered = answer_text.lower()
    # Conditional safety advice ("if you have any urgent symptoms...") is not an assertion
    # about the user; only unconditional "you have ..." statements count as diagnostic.
    lowered = re.sub(r"\b(?:if|should|whether|when|in case)\s+you have\b", "", lowered)

    diagnostic_assertions = [
        "you have", "you are suffering from", "this means you have",
        "you are diagnosed", "confirms that you have",
    ]
    for phrase in diagnostic_assertions:
        if phrase in lowered:
            return False, f"Safety check: answer contains diagnostic phrasing ('{phrase}')."

    allowed = set()
    for snippet in evidence_snippets:
        allowed |= _measurement_tokens(snippet)

    # Citation identifiers (chunk ids, filenames) are not health values.
    cleaned = re.sub(r"chk_[0-9a-f]+", " ", answer_text)
    cleaned = re.sub(r"[\w.-]+\.pdf", " ", cleaned, flags=re.IGNORECASE)
    for token in _measurement_tokens(cleaned) - allowed:
        return False, (
            f"Safety check: measurement '{token}' does not appear in any evidence snippet."
        )

    return True, None
