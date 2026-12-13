"""Use Unicode code-point offsets into the original, unchanged message."""

import re
from collections.abc import Iterable
from dataclasses import dataclass


@dataclass(frozen=True, order=True)
class Span:
    start: int
    end: int
    kind: str
    related: tuple[str, ...] = ()


class ReviewRequired(ValueError):
    """Do not release this message until its spans have been resolved."""


# One code point in, one out. Matching never rewrites the source string.
_DIGITS = str.maketrans(
    "＋０１２３４５６７８９零一二三四五六七八九〇幺Ｘｘ．－",
    "+0123456789012345678901Xx.-",
)
_MOBILE = re.compile(r"(?<!\d)(?:\+86[ .-]?)?1[3-9]\d[ .-]?\d{4}[ .-]?\d{4}(?!\d)")
_ID = re.compile(r"(?<!\d)\d{17}[0-9Xx](?!\d)")
_LANDLINE = re.compile(r"(?<!\d)0\d{2,3}[- ]\d{7,8}(?!\d)")
_SUFFIX = re.compile(r"尾号(?:是|为)?[ ：:]*([0-9]{4})(?!\d)")


def rule_spans(text: str, keywords: Iterable[str] = ()) -> list[Span]:
    """Propose sensitive spans, including malformed IDs. No checksum filtering."""
    normalized = text.translate(_DIGITS)
    hits = set()
    for kind, pattern, group in (
        ("电话", _MOBILE, 0),
        ("电话", _LANDLINE, 0),
        ("身份证", _ID, 0),
        ("尾号", _SUFFIX, 1),
    ):
        for match in pattern.finditer(normalized):
            hits.add(Span(*match.span(group), kind))
    if isinstance(keywords, str):
        raise TypeError("keywords must be a collection of strings")
    for word in keywords:
        if not isinstance(word, str) or not word.strip():
            raise ValueError("invalid keyword")
        offset = text.find(word)
        while offset >= 0:
            hits.add(Span(offset, offset + len(word), "自定义"))
            offset = text.find(word, offset + 1)
    return sorted(hits)


def validate_spans(text: str, candidates: Iterable[Span]) -> tuple[Span, ...]:
    """Reject invalid or conflicting spans before assigning any identifiers."""
    unique = set()
    for span in candidates:
        if not (
            isinstance(span, Span)
            and type(span.start) is int
            and type(span.end) is int
            and 0 <= span.start < span.end <= len(text)
            and isinstance(span.kind, str)
            and span.kind.strip()
        ):
            raise ReviewRequired("invalid span")
        unique.add(span)
    ordered = tuple(sorted(unique))
    if any(a.end > b.start for a, b in zip(ordered, ordered[1:])):
        raise ReviewRequired("overlapping spans")
    return ordered
