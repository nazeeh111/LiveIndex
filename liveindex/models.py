"""Public immutable values. Positions are one-based, boxes normalized from top left."""

from __future__ import annotations

from dataclasses import asdict, dataclass, replace
from hashlib import sha256

Box = tuple[float, float, float, float]


class Conflict(RuntimeError):
    """The expected snapshot was superseded. Re-read the inputs before retrying."""


@dataclass(frozen=True, slots=True)
class Part:
    text: str
    line: int = 1
    column: int = 1
    page: int | None = None
    box: Box | None = None

    def __post_init__(self):
        if not self.text.strip() or "\x00" in self.text:
            raise ValueError("A part needs nonblank text without NULs")
        if min(self.line, self.column, self.page if self.page is not None else 1) < 1:
            raise ValueError("Positions start at 1")
        if self.box is not None:
            x, y, w, h = self.box
            if not (0 <= x < x + w <= 1.00001 and 0 <= y < y + h <= 1.00001):
                raise ValueError("Invalid normalized box")


def split(text: str, *, page: int | None = None, limit: int = 1050) -> tuple[Part, ...]:
    """Keep complete lines together when possible and track columns on long lines."""
    if limit < 16:
        raise ValueError("limit must be at least 16")
    parts = []
    pos = retained = 0
    line = column = 1
    while pos < len(text):
        end = min(pos + limit, len(text))
        if end < len(text):
            cut = text.rfind("\n", pos, end)
            if cut < pos:
                cut = text.rfind(" ", pos + limit // 2, end)
            if cut >= pos:
                end = cut + 1
        # Keep whitespace-only ranges with a neighboring passage. Logical
        # notes must be reconstructible byte for byte from the saved parts.
        if text[pos:end].strip():
            body = text[retained:end]
            parts.append(Part(body, line, column, page))
            count = body.count("\n")
            line += count
            column = len(body) - body.rfind("\n") if count else column + len(body)
            retained = end
        pos = end
    if parts and retained < len(text):
        parts[-1] = replace(parts[-1], text=parts[-1].text + text[retained:])
    return tuple(parts)


@dataclass(frozen=True, slots=True)
class Region:
    """An encoded view of a specific page of a specific source."""

    model: str
    digest: str
    page: int
    box: Box | None
    vector: bytes


@dataclass(frozen=True, slots=True)
class Source:
    key: str
    parts: tuple[Part, ...]
    digest: str
    size: int
    kind: str = "text"
    issue: str | None = None
    root: str | None = None
    regions: tuple[Region, ...] = ()

    @classmethod
    def text(cls, key: str, body: str, **kwargs) -> Source:
        raw = body.encode()
        return cls(key, split(body), sha256(raw).hexdigest(), len(raw), **kwargs)


@dataclass(frozen=True, slots=True)
class Hit:
    key: str
    digest: str
    kind: str
    source_revision: int
    chunk: int
    text: str
    score: float
    line: int
    column: int
    page: int | None
    box: Box | None
    start: int
    end: int
    root: str | None


@dataclass(frozen=True, slots=True)
class Results:
    revision: int
    gaps: int
    hits: tuple[Hit, ...]
    elapsed_ms: float

    def as_dict(self):
        return asdict(self)
