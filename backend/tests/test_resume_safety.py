"""Hostile PDFs: refused quickly, without large memory use.

Regression for 2026-12-03: with pypdf's default limits, a 50 KB PDF whose page stream
inflates to 50 MB took 55 s and 640 MiB to parse.
"""

from __future__ import annotations

import contextlib
import time
import tracemalloc
import zlib

import pytest

from hunter_ai.resume.parse import ResumeError, parse_resume


def _pdf(content: bytes, pages: int = 1) -> bytes:
    """Minimal valid PDF whose page(s) share one Flate-compressed content stream."""
    stream = zlib.compress(content, 9)
    kids = " ".join(f"{3 + i} 0 R" for i in range(pages))
    content_id, font_id = 3 + pages, 4 + pages
    objs = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        f"<< /Type /Pages /Kids [{kids}] /Count {pages} >>".encode(),
        *[
            f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents {content_id} 0 R"
            f" /Resources << /Font << /F1 {font_id} 0 R >> >> >>".encode()
            for _ in range(pages)
        ],
        b"<< /Length %d /Filter /FlateDecode >>\nstream\n" % len(stream) + stream + b"\nendstream",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    out = b"%PDF-1.4\n"
    offsets = []
    for i, obj in enumerate(objs, 1):
        offsets.append(len(out))
        out += b"%d 0 obj\n" % i + obj + b"\nendobj\n"
    xref = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objs) + 1)
    out += b"".join(b"%010d 00000 n \n" % o for o in offsets)
    out += b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (
        len(objs) + 1,
        xref,
    )
    return out


def _bounded(fn: object, *args: object) -> tuple[float, float]:
    tracemalloc.start()
    t = time.perf_counter()
    try:
        fn(*args)  # type: ignore[operator]
    finally:
        seconds = time.perf_counter() - t
        peak = tracemalloc.get_traced_memory()[1] / 2**20
        tracemalloc.stop()
    return seconds, peak


def test_normal_pdf_still_parses() -> None:
    text = parse_resume(_pdf(b"BT /F1 12 Tf 72 712 Td (Python and SQL) Tj ET"), "cv.pdf").text
    assert "Python and SQL" in text


def test_decompression_bomb_is_refused_fast() -> None:
    bomb = _pdf(b"BT /F1 12 Tf 72 712 Td (" + b"A" * (50 * 2**20) + b") Tj ET")
    assert len(bomb) < 100_000  # 50 MB once inflated

    def parse() -> None:
        with pytest.raises(ResumeError, match="too large or too complex"):
            parse_resume(bomb, "cv.pdf")

    seconds, peak_mib = _bounded(parse)
    assert seconds < 5 and peak_mib < 100


def test_token_flood_without_text_stays_cheap() -> None:
    # No text at all, so the character cap never triggers: 900 k tokens per page, on 10
    # pages sharing the same stream. Refused or parsed, it must stay cheap.
    flood = _pdf(b"1 1 m " * 300_000, pages=10)

    def parse() -> None:
        with contextlib.suppress(ResumeError):
            parse_resume(flood, "cv.pdf")

    seconds, peak_mib = _bounded(parse)
    assert seconds < 10 and peak_mib < 200
