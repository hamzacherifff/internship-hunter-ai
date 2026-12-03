"""Resume parsing: PDF or plain text -> text, sections, skills, languages.

Safety (an uploaded file is untrusted input):
- size capped by the API before parsing; the PDF signature (%PDF-) is checked;
- at most MAX_PAGES pages are read and the extracted text is capped;
- decompression and parsing budgets (PDF_LIMITS) are far below pypdf's defaults. With the
  defaults, a 50 KB file whose page stream inflates to 50 MB took 55 s and 640 MiB to
  parse (measured 2026-12-03): a denial of service. A real résumé page needs well under
  1 MB of content stream, so a file over the limits is refused instead;
- encrypted PDFs are refused; nothing in the file is executed (pypdf only reads text);
- the file itself is never stored: only the extracted text, which the user can delete.

The parser SUGGESTS profile fields; the user confirms them. Nothing is invented: every
suggested skill is a taxonomy skill literally present in the text.
"""

from __future__ import annotations

import io
import re
from dataclasses import dataclass, field
from typing import Any

from pypdf import PdfReader, apply_configuration
from pypdf.errors import LimitReachedError, PdfReadError

from hunter_ai.matching.skills import extract_skills

MAX_PAGES = 10
MAX_CHARS = 50_000
PDF_LIMITS: dict[str, Any] = {
    "zlib_maximum_output_length": 2_000_000,  # bytes inflated per stream (default 75 MB)
    "lzw_maximum_output_length": 2_000_000,
    "run_length_maximum_output_length": 2_000_000,
    "brotli_maximum_output_length": 2_000_000,
    "maximum_declared_stream_length": 5_000_000,
    "stream_decoding_work_maximum_length": 20_000_000,  # default 300 MB
    "stream_parsing_work_maximum_count": 200_000,  # content-stream tokens (default 2 M)
    "xform_maximum_invocations_per_extraction": 200,
}


class ResumeError(ValueError):
    pass


SECTION_HEADINGS: dict[str, tuple[str, ...]] = {
    "education": ("education", "formation", "formations", "academic background", "études"),
    "experience": (
        "experience", "experiences", "work experience", "professional experience",
        "expérience", "expériences", "expérience professionnelle", "employment",
    ),
    "projects": ("projects", "projets", "personal projects", "academic projects"),
    "skills": ("skills", "technical skills", "compétences", "competences", "tools"),
    "languages": ("languages", "langues"),
    "certifications": ("certifications", "certificates", "certificats"),
    "interests": ("interests", "centres d'intérêt", "hobbies", "activities"),
}  # fmt: skip
_HEADING_TO_SECTION = {h: s for s, hs in SECTION_HEADINGS.items() for h in hs}

LANGUAGES = {
    "english": ("english", "anglais"),
    "french": ("french", "français", "francais"),
    "spanish": ("spanish", "espagnol"),
    "german": ("german", "allemand"),
    "italian": ("italian", "italien"),
    "arabic": ("arabic", "arabe"),
    "portuguese": ("portuguese", "portugais"),
    "chinese": ("chinese", "mandarin", "chinois"),
    "japanese": ("japanese", "japonais"),
    "dutch": ("dutch", "néerlandais"),
}


@dataclass
class ParsedResume:
    text: str
    sections: dict[str, str] = field(default_factory=dict)
    skills: list[str] = field(default_factory=list)
    languages: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


def pdf_text(data: bytes) -> tuple[str, list[str]]:
    if not data.startswith(b"%PDF-"):
        raise ResumeError("not a PDF file")
    try:
        with apply_configuration(**PDF_LIMITS):
            return _pdf_text(data)
    except LimitReachedError as e:
        raise ResumeError("PDF too large or too complex once decompressed") from e


def _pdf_text(data: bytes) -> tuple[str, list[str]]:
    try:
        reader = PdfReader(io.BytesIO(data))
        if reader.is_encrypted:
            raise ResumeError("encrypted PDFs are not supported")
        warnings = []
        pages = reader.pages
        if len(pages) > MAX_PAGES:
            warnings.append(f"only the first {MAX_PAGES} pages were read")
        parts: list[str] = []
        total = 0
        for page in list(pages)[:MAX_PAGES]:
            chunk = page.extract_text() or ""
            parts.append(chunk)
            total += len(chunk)
            if total > MAX_CHARS:
                break
    except PdfReadError as e:
        raise ResumeError("unreadable PDF") from e
    text = "\n".join(parts)
    if not text.strip():
        warnings.append("no text found: the PDF may be a scanned image (OCR is not supported)")
    return text, warnings


def split_sections(text: str) -> dict[str, str]:
    """A line that is only a known heading starts a section (case and accents tolerated)."""
    sections: dict[str, list[str]] = {}
    current = "header"
    for line in text.splitlines():
        key = re.sub(r"[^\w' ]+", "", line).strip().lower()
        if key in _HEADING_TO_SECTION and len(line.strip()) <= 40:
            current = _HEADING_TO_SECTION[key]
            continue
        sections.setdefault(current, []).append(line)
    return {k: "\n".join(v).strip() for k, v in sections.items() if "".join(v).strip()}


def detect_languages(text: str) -> list[str]:
    low = text.lower()
    return [
        lang
        for lang, words in LANGUAGES.items()
        if any(re.search(rf"\b{re.escape(w)}\b", low) for w in words)
    ]


def parse_resume(data: bytes, filename: str) -> ParsedResume:
    if filename.lower().endswith(".pdf"):
        text, warnings = pdf_text(data)
    elif filename.lower().endswith((".txt", ".md")):
        try:
            text, warnings = data.decode("utf-8"), []
        except UnicodeDecodeError as e:
            raise ResumeError("text files must be UTF-8") from e
    else:
        raise ResumeError("supported formats: PDF, TXT, MD")
    text = text[:MAX_CHARS].replace("\x00", "")
    sections = split_sections(text)
    # Languages are looked for in their own section when there is one (a CV mentioning
    # "French Riviera" in a job title should not add French).
    lang_text = sections.get("languages", text)
    return ParsedResume(
        text=text,
        sections=sections,
        skills=extract_skills(text),
        languages=detect_languages(lang_text),
        warnings=warnings,
    )
