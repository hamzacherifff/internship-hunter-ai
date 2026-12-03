"""Deterministic eligibility checks: duration, start date, final year, languages, work
authorisation, country.

Each check returns one of three verdicts:
- "ok": the posting states something compatible (sentence quoted);
- "issue": the posting states something incompatible (sentence quoted, never invented);
- "unknown": the posting says nothing. Nothing is assumed: missing information lowers the
  recommendation's confidence, not its score.
A preference ("ideally", "idéalement", "preferred") is never an incompatibility.
English and French postings are supported.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date
from typing import Literal

Verdict = Literal["ok", "issue", "unknown"]


@dataclass(frozen=True)
class Check:
    name: str
    verdict: Verdict
    detail: str
    evidence: str | None = None  # exact sentence from the posting
    # A "hard" incompatibility (duration, dates, language...) caps the score; an unmet
    # preference (country outside the user's list) only lowers it.
    hard: bool = True


@dataclass(frozen=True)
class Constraints:
    """What a user can accept. No field is specific to one person."""

    earliest_start: date
    latest_start: date
    duration_months: tuple[int, int]  # (min, max)
    languages: frozenset[str]  # lowercase English names: {"english", "french"}
    target_countries: frozenset[str]  # ISO-2 codes; empty = anywhere
    authorized_countries: frozenset[str]  # countries where no sponsorship is needed
    final_year: bool = False
    blocked_countries: frozenset[str] = field(default_factory=frozenset)
    # Degree currently pursued: "bachelor", "master" or "phd"; None = not stated.
    degree_level: str | None = None


PREFERENCE = re.compile(
    r"pr[ée]f[ée]r|souhait|id[ée]al|prefer|ideally|penultimate|avant.dernière|césure|"
    r"ou (?:en )?(?:M1|Master 1)",
    re.I,
)
FINAL_YEAR = re.compile(
    r"(?:étudiant(?:\(e\)|e)?\s+en\s+derni[èe]re ann[ée]e|stage de fin d.[ée]tudes?"
    r"|final.year internship"
    r"|(?:must be|must currently be|required to be|you are) (?:in (?:your|the) )?final.year"
    r"|final.year (?:student|undergraduate)s? (?:only|required))",
    re.I,
)
MONTHS = (
    r"(?:janvier|f[ée]vrier|mars|avril|mai|juin|juillet|ao[uû]t|septembre|octobre|novembre"
    r"|d[ée]cembre|january|february|march|april|may|june|july|august|september|october"
    r"|november|december|\d{1,2}/\d{4}|20\d\d)"
)
START_PATTERN = re.compile(
    r"start date|internship (?:can start|beginning|starting)|démarrage|début du stage"
    r"|(?:starting (?:in |from )?|from |à partir d(?:e |u |')|dès (?:le |l')?)"
    rf"(?:\d{{1,2}}(?:er)? )?(?:early |mid |late |début |fin )?{MONTHS}",
    re.I,
)
MONTH_NUMBERS = {
    "jan": 1, "janv": 1, "january": 1, "janvier": 1, "feb": 2, "february": 2, "fevrier": 2,
    "février": 2, "march": 3, "mars": 3, "april": 4, "avril": 4, "may": 5, "mai": 5,
    "june": 6, "juin": 6, "july": 7, "juillet": 7, "august": 8, "aout": 8, "août": 8,
    "september": 9, "septembre": 9, "october": 10, "octobre": 10, "november": 11,
    "novembre": 11, "december": 12, "décembre": 12, "decembre": 12,
}  # fmt: skip


def sentences(text: str) -> list[str]:
    return [s.strip() for s in re.split(r"(?<=[.!?;])\s+|\n", text) if s.strip()]


# ------------------------------------------------------------------ duration

DURATION = re.compile(
    r"\b(\d{1,2})\s*(?:(?:-|–|to|à|a|or|ou)\s*(\d{1,2})\s*)?-?\s*(months?|mois|weeks?|semaines?)\b",
    re.I,
)
# "contract" is not part of it: "3 months free for any car insurance contract" (an insurer's
# advert copied into a posting) was read as an internship duration on real data.
CONTEXT = re.compile(r"intern|stage|program|duration|durée|duree", re.I)
# "Minimum 3-month internship" is a lower bound: 4 to 6 months satisfies it.
LOWER_BOUND = re.compile(
    r"(?:minimum|at least|au moins|au minimum|min\.?)(?:\s+(?:of|de))?\s*$", re.I
)
CONTEXT_WINDOW = 80  # characters around the duration where "internship" must appear


def check_duration(text: str, c: Constraints) -> Check:
    lo_ok, hi_ok = c.duration_months
    for s in sentences(text):
        m = DURATION.search(s)
        if not m or not CONTEXT.search(
            s[max(0, m.start() - CONTEXT_WINDOW) : m.end() + CONTEXT_WINDOW]
        ):
            continue
        a = int(m[1])
        b = int(m[2]) if m[2] else a
        months = (a, b) if m[3].lower().startswith(("month", "mois")) else (a / 4.33, b / 4.33)
        if LOWER_BOUND.search(s[: m.start()]):
            months = (months[0], float(hi_ok))  # "at least N": up to hi_ok is possible
        if months[1] < lo_ok and not PREFERENCE.search(s):
            return Check("duration", "issue", f"{m[0]} is shorter than {lo_ok} months", s)
        if months[0] > hi_ok and not PREFERENCE.search(s):
            return Check("duration", "issue", f"{m[0]} is longer than {hi_ok} months", s)
        return Check("duration", "ok", f"{m[0]} fits {lo_ok}-{hi_ok} months", s)
    return Check("duration", "unknown", "duration not stated")


# ------------------------------------------------------------------ start date

MONTH_WORD = re.compile(r"\b([A-Za-zéûÉ]+)\.?(?:\s+(20\d\d))?\b")


def start_months(phrase: str) -> list[tuple[int, int]]:
    """Start months with their year. A year applies to the months listed before it:
    "February, March, April, May, or June 2027" -> February to June 2027 (not June only)."""
    found: list[tuple[int, int]] = []
    pending: list[int] = []
    for word, year in MONTH_WORD.findall(phrase):
        month = MONTH_NUMBERS.get(word.lower())
        # Lowercase "may" is the English verb ("you may start"), not the month.
        if month is None or word == "may":
            continue
        pending.append(month)
        if year:
            found.extend((int(year), m) for m in pending)
            pending = []
    return found


def check_start(text: str, c: Constraints) -> Check:
    earliest = (c.earliest_start.year, c.earliest_start.month)
    latest = (c.latest_start.year, c.latest_start.month)
    for s in sentences(text):
        if not START_PATTERN.search(s):
            continue
        dates = start_months(s)
        if not dates or PREFERENCE.search(s):  # "ideally January": a wish, not a rule
            continue
        flexible = re.search(r"\bor later\b|ou plus tard|flexib|rolling|onwards?", s, re.I)
        if max(dates) < earliest and not flexible:
            return Check("start", "issue", "start date is before your availability", s)
        if min(dates) > latest:
            return Check("start", "issue", "start date is after your latest start", s)
        return Check("start", "ok", "start date compatible", s)
    return Check("start", "unknown", "start date not stated")


# ------------------------------------------------------------------ final year


def final_year_requirement(text: str) -> str | None:
    for s in sentences(text):
        if FINAL_YEAR.search(s) and not PREFERENCE.search(s):
            return s
    return None


def check_final_year(text: str, c: Constraints) -> Check:
    quote = final_year_requirement(text)
    if quote is None:
        return Check("final_year", "unknown", "no final-year requirement found")
    if c.final_year:
        return Check("final_year", "ok", "final-year requirement met", quote)
    return Check("final_year", "issue", "requires final-year students", quote)


# ------------------------------------------------------------------ languages

LANGUAGE_NAMES = {
    "english": ("english", "anglais"),
    "french": ("french", "français", "francais"),
    "german": ("german", "allemand", "deutsch"),
    "spanish": ("spanish", "espagnol"),
    "italian": ("italian", "italien"),
    "dutch": ("dutch", "néerlandais", "neerlandais"),
    "portuguese": ("portuguese", "portugais"),
    "arabic": ("arabic", "arabe"),
    "mandarin": ("mandarin", "chinese", "chinois"),
    "japanese": ("japanese", "japonais"),
    "korean": ("korean", "coréen"),
    "swedish": ("swedish", "suédois"),
    "danish": ("danish", "danois"),
    "polish": ("polish", "polonais"),
}
REQUIRED = re.compile(
    r"fluen|native|proficien|required|mandatory|must|essential|business level|courant|"
    r"bilingue|maîtrise|maitrise|obligatoire|exigé|indispensable|C1|C2",
    re.I,
)


def check_languages(text: str, c: Constraints) -> Check:
    met: str | None = None
    for s in sentences(text):
        if not REQUIRED.search(s) or PREFERENCE.search(s) or re.search(r"\bplus\b|a plus", s):
            continue
        for lang, names in LANGUAGE_NAMES.items():
            if any(re.search(rf"\b{re.escape(n)}\b", s, re.I) for n in names):
                if lang not in c.languages:
                    return Check("languages", "issue", f"{lang.title()} required", s)
                met = met or s
    if met:
        return Check("languages", "ok", "required languages spoken", met)
    return Check("languages", "unknown", "no language requirement found")


# ------------------------------------------------------------------ degree level

DEGREE_RANK = {"bachelor": 1, "master": 2, "phd": 3}
TITLE_DEGREE = (
    ("phd", re.compile(r"\bph\.?\s?d\b|\bdoctoral\b|\bdoctorant", re.I)),
    ("master", re.compile(r"\bmaster'?s\b|\bmsc\b|\bgraduate intern", re.I)),
    ("bachelor", re.compile(r"\bundergrad(?:uate)?\b|\bbachelor'?s\b", re.I)),
)
TEXT_DEGREE = (
    (
        "phd",
        re.compile(
            r"(?:currently|actively) (?:enrolled in|pursuing) a (?:ph\.?d|doctora)"
            r"|(?:must|should) be (?:a |currently )?(?:ph\.?d|doctoral) (?:student|candidate)"
            r"|ph\.?d\.? (?:students?|candidates?) only",
            re.I,
        ),
    ),
)


def degree_requirement(text: str) -> tuple[str, str] | None:
    """(required level, quote): from the title first (its first line), then from an explicit
    requirement sentence. "PhD is a plus" is a preference, not a requirement."""
    title = text.split("\n", 1)[0]
    for level, pattern in TITLE_DEGREE:
        if pattern.search(title):
            return level, title
    for s in sentences(text):
        if PREFERENCE.search(s) or re.search(r"\bplus\b", s):
            continue
        for level, pattern in TEXT_DEGREE:
            if pattern.search(s):
                return level, s
    return None


def check_degree(text: str, c: Constraints) -> Check:
    found = degree_requirement(text)
    if found is None:
        return Check("degree", "unknown", "no degree level stated")
    level, quote = found
    if c.degree_level is None:
        return Check("degree", "unknown", f"targets {level} students; your level is not set", quote)
    have, need = DEGREE_RANK[c.degree_level], DEGREE_RANK[level]
    if have == need:
        return Check("degree", "ok", f"targets {level} students", quote)
    if have < need:
        return Check("degree", "issue", f"targets {level} students", quote)
    # Over-qualified (a master's student on an undergraduate role): often still possible.
    return Check("degree", "issue", f"targets {level} students", quote, hard=False)


# ------------------------------------------------------------------ work authorisation

NO_SPONSOR = re.compile(
    r"(?:not|unable to|cannot|can't|do not|does not|won't|will not)\s+(?:be able to\s+)?"
    r"(?:offer|provide|sponsor)[\w\s]{0,20}(?:visa|sponsorship)|no (?:visa )?sponsorship|"
    r"(?:must|need to) (?:be|have) (?:legally )?(?:authori[sz]ed|the right) to work|"
    r"right to work in|work authori[sz]ation (?:is )?required",
    re.I,
)


def check_work_authorization(text: str, country: str | None, c: Constraints) -> Check:
    for s in sentences(text):
        if NO_SPONSOR.search(s):
            if country and country in c.authorized_countries:
                return Check("work_authorization", "ok", f"authorized to work in {country}", s)
            return Check("work_authorization", "issue", "no visa sponsorship stated", s)
    return Check("work_authorization", "unknown", "sponsorship policy not stated")


# ------------------------------------------------------------------ country


def check_country(country: str | None, c: Constraints) -> Check:
    if not country:
        return Check("country", "unknown", "country unknown")
    if country in c.blocked_countries:
        return Check("country", "issue", f"{country} is excluded in your preferences")
    if c.target_countries and country not in c.target_countries:
        return Check("country", "issue", f"{country} is not in your target countries", hard=False)
    return Check("country", "ok", f"{country} is a target country")


def run_checks(text: str, country: str | None, c: Constraints) -> list[Check]:
    return [
        check_country(country, c),
        check_duration(text, c),
        check_start(text, c),
        check_final_year(text, c),
        check_degree(text, c),
        check_languages(text, c),
        check_work_authorization(text, country, c),
    ]
