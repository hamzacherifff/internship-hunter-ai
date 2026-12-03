"""Tokenisation for lexical retrieval.

Choices:
- accents removed and case folded: "Modélisation" and "modelisation" are the same token;
- French and English stop words removed ("the", "des"...): they say nothing about the job;
- technical tokens keep "+", "#" and inner dots: "c++", "c#", "node.js".
No stemming: it helps little on short bilingual postings and makes explanations unreadable
("learn" instead of "learning").
"""

from __future__ import annotations

import re
import unicodedata

TOKEN = re.compile(r"[a-z0-9][a-z0-9+#]*(?:\.[a-z0-9]+)*")
COMBINING = re.compile(r"[̀-ͯ᪰-᫿᷀-᷿⃐-⃿︠-︯]")

STOP_WORDS = frozenset(
    """
    a an and are as at be been but by can for from has have in into is it its of on or our
    that the their this to was we were will with you your they them who what which when
    where how all any each more most other some such than too very just also about over
    within across per via etc us
    le la les un une des du de d l et ou en au aux ce ces cet cette dans par pour sur avec
    sans sous est sont être avoir nous vous ils elles qui que quoi dont leur leurs notre
    nos votre vos son sa ses se ne pas plus ainsi chez entre vers afin tout tous toute
    toutes
    """.split()  # noqa: SIM905 (more readable than a 130-item list literal)
)


def fold(text: str) -> str:
    """Lowercase without accents: "Élève" -> "eleve"."""
    if text.isascii():  # most common case: nothing to strip
        return text.casefold()
    # NFKD splits "é" into "e" + a combining accent (U+0301), removed by a C-level regex:
    # about 10x faster than a Python per-character loop on a long posting.
    return COMBINING.sub("", unicodedata.normalize("NFKD", text)).casefold()


def tokenize(text: str) -> list[str]:
    """Useful tokens, in order (repetitions are kept: they count for term frequency)."""
    return [t for t in TOKEN.findall(fold(text)) if len(t) > 1 and t not in STOP_WORDS]
