"""Normalisation of raw postings: HTML to text, canonical identity, country, remote flag.

Canonical identity (for cross-source deduplication): the same internship is often published
on the company's ATS board and on an aggregator, or in several cities. Two postings are the
same job when their normalised company, title and location are equal:
"Acme Inc." / "Data Intern (M/F/D)" / "Paris, France" -> "acme|data intern|paris france".
"""

from __future__ import annotations

import hashlib
import html
import re
import unicodedata
from datetime import date, datetime
from html.parser import HTMLParser

DESCRIPTION_LIMIT = 60_000


class _Text(HTMLParser):
    BLOCK = {"p", "div", "br", "li", "tr", "h1", "h2", "h3", "h4", "table", "td", "ul", "ol"}

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self._skip = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in {"script", "style", "head"}:
            self._skip += 1
        if tag in self.BLOCK:
            self.parts.append("\n")

    def handle_endtag(self, tag: str) -> None:
        if tag in {"script", "style", "head"} and self._skip:
            self._skip -= 1

    def handle_data(self, data: str) -> None:
        if not self._skip:
            self.parts.append(data)


def html_to_text(raw: str, unescape_first: bool = False) -> str:
    """Readable text, nothing executed. Greenhouse returns escaped HTML (&lt;p&gt;):
    `unescape_first` decodes it before parsing."""
    if unescape_first:
        raw = html.unescape(raw)
    parser = _Text()
    parser.feed(raw)
    text = "".join(parser.parts)
    text = re.sub(r"[ \t ]+", " ", text)
    text = re.sub(r"\n\s*\n+", "\n", text)
    return truncate(text.strip(), DESCRIPTION_LIMIT)


def truncate(text: str, limit: int) -> str:
    return text if len(text) <= limit else text[: limit - 1] + "…"


# Gender markers common in titles: "(H/F)", "m/f/d", "(all genders)"...
_GENDER = re.compile(
    r"\(?\b(h ?/ ?f|f ?/ ?h|m ?/ ?f(?: ?/ ?d)?|f ?/ ?m|w ?/ ?m ?/ ?d|m ?/ ?w ?/ ?d"
    r"|h ?/ ?f ?/ ?x|x ?/ ?f ?/ ?m|f ?/ ?m ?/ ?x|m ?/ ?f ?/ ?x)\b\)?"
    r"|\(all genders\)",
    re.IGNORECASE,
)


def normalize(text: str) -> str:
    """'Stagiaire Data (H/F) – Paris' -> 'stagiaire data paris'."""
    text = _GENDER.sub(" ", text)
    text = unicodedata.normalize("NFKD", text)
    text = "".join(c for c in text if not unicodedata.combining(c))
    text = re.sub(r"[^a-z0-9]+", " ", text.lower())
    return " ".join(text.split())


COMPANY_SUFFIXES = {
    "inc", "llc", "ltd", "limited", "plc", "corp", "corporation", "co", "company",
    "sas", "sa", "sarl", "gmbh", "ag", "bv", "nv", "spa", "srl",
    "technologies", "technology", "group", "groupe", "holding", "holdings",
}  # fmt: skip


def company_key(company: str) -> str:
    """'Acme Technologies Inc.' -> 'acme'."""
    words = normalize(company).split()
    while len(words) > 1 and words[-1] in COMPANY_SUFFIXES:
        words.pop()
    return " ".join(words)


def canonical_key(company: str, title: str, location: str) -> str:
    """Stable 64-hex identity of a job across sources."""
    raw = "|".join([company_key(company), normalize(title), normalize(location)])
    return hashlib.sha256(raw.encode()).hexdigest()


def content_hash(title: str, description: str) -> str:
    """Changes when the posting text changes (then embeddings must be recomputed)."""
    return hashlib.sha256(f"{title}\0{description}".encode()).hexdigest()


INTERNSHIP = re.compile(
    r"\b(intern|interns|internship|internships|stage|stages|stagiaire|stagiaires|"
    r"trainee|praktikum|praktikant|praktikantin|working student|werkstudent|"
    r"pr[aá]cticas|becario|stagista|tirocinio)\b",
    re.IGNORECASE,
)


def looks_like_internship(title: str) -> bool:
    """Title filter applied before storing: a company may publish 400 jobs and 5 internships."""
    return INTERNSHIP.search(title) is not None


REMOTE = re.compile(r"\b(remote|t[ée]l[ée]travail|full.?remote|home.?office)\b", re.IGNORECASE)


def is_remote(*texts: str) -> bool:
    return any(REMOTE.search(t) for t in texts if t)


COUNTRY_NAMES = {
    "france": "FR", "united states": "US", "united states of america": "US", "usa": "US",
    "us": "US", "united kingdom": "GB", "uk": "GB", "england": "GB", "germany": "DE",
    "deutschland": "DE", "spain": "ES", "espana": "ES", "italy": "IT", "italia": "IT",
    "netherlands": "NL", "switzerland": "CH", "suisse": "CH", "schweiz": "CH",
    "belgium": "BE", "belgique": "BE", "ireland": "IE", "portugal": "PT", "austria": "AT",
    "luxembourg": "LU", "denmark": "DK", "sweden": "SE", "norway": "NO", "finland": "FI",
    "poland": "PL", "canada": "CA", "singapore": "SG", "japan": "JP", "india": "IN",
    "australia": "AU", "united arab emirates": "AE", "uae": "AE", "saudi arabia": "SA",
    "qatar": "QA", "morocco": "MA", "maroc": "MA", "brazil": "BR", "mexico": "MX",
}  # fmt: skip
CITIES = {
    "paris": "FR", "lyon": "FR", "marseille": "FR", "toulouse": "FR", "nantes": "FR",
    "lille": "FR", "bordeaux": "FR", "london": "GB", "manchester": "GB", "berlin": "DE",
    "munich": "DE", "hamburg": "DE", "frankfurt": "DE", "madrid": "ES", "barcelona": "ES",
    "amsterdam": "NL", "zurich": "CH", "geneva": "CH", "geneve": "CH", "dublin": "IE",
    "brussels": "BE", "bruxelles": "BE", "milan": "IT", "lisbon": "PT", "stockholm": "SE",
    "copenhagen": "DK", "new york": "US", "san francisco": "US", "boston": "US",
    "seattle": "US", "toronto": "CA", "singapore": "SG", "dubai": "AE",
}  # fmt: skip
ISO2 = set(COUNTRY_NAMES.values()) | set(CITIES.values())


def country_code(value: str | None) -> str | None:
    """ISO-2 code from a code, a country name or a location string ('Paris, France')."""
    if not value:
        return None
    v = value.strip()
    if len(v) == 2 and v.upper() in ISO2 | {"US", "GB"}:
        return v.upper()
    folded = normalize(v)
    if folded in COUNTRY_NAMES:
        return COUNTRY_NAMES[folded]
    # Location string: look for a country name, then a known city, from the end.
    parts = [normalize(p) for p in re.split(r"[,/|;()-]", v) if p.strip()]
    for part in reversed(parts):
        if part in COUNTRY_NAMES:
            return COUNTRY_NAMES[part]
    for part in parts:
        if part in CITIES:
            return CITIES[part]
    return None


def safe_url(url: str | None) -> str | None:
    """Keep only http(s) links: a vendor payload must not be able to store a
    `javascript:` or `data:` URL that the web app would render as a link."""
    if not url:
        return None
    u = url.strip()
    return u[:1000] if u.lower().startswith(("https://", "http://")) else None


def parse_date(value: str | int | float | None) -> date | None:
    """ISO-8601 string or epoch milliseconds (Lever) to a date; None if unparseable."""
    if value is None or value == "":
        return None
    try:
        if isinstance(value, int | float):
            return datetime.fromtimestamp(value / 1000).date()
        return datetime.fromisoformat(value.replace("Z", "+00:00")).date()
    except (ValueError, OverflowError, OSError):
        return None
