"""Offline encoders. A fingerprint names all weights, tokenization and preprocessing."""

from __future__ import annotations

import hashlib
import re
from typing import Protocol

import numpy as np


class Encoder(Protocol):
    fingerprint: str
    dimensions: int

    def encode(self, texts: list[str]) -> np.ndarray: ...


def normalized(encoder: Encoder, texts: list[str]) -> np.ndarray:
    vectors = np.asarray(encoder.encode(texts), dtype=np.float32)
    if vectors.shape != (len(texts), encoder.dimensions):
        raise ValueError("Unexpected encoder output shape")
    lengths = np.linalg.norm(vectors, axis=1, keepdims=True)
    if not np.isfinite(lengths).all() or (lengths <= 0).any():
        raise ValueError("Encoder returned a zero or nonfinite vector")
    return np.ascontiguousarray(vectors / lengths)


# Small transparent vocabulary for the dependency-light offline fallback.
_GROUPS = """
remove delete discard purge erase drop deletion deleted evict
recover recovery restore rollback undo repair restart
interruption interrupted crash crashed failure failed fault outage
auth login signin password credential credentials authentication
fast quick speed latency performance accelerate optimize
slow delay stall pause wait
cache cached caching memoize memoization retain retained
storage disk space bytes size footprint
edit modify mutation update change changes replace changing
document file files docs source sources
search lookup query retrieve retrieval find
picture image photo scan scanned figure diagram illustration
automobile auto car vehicle
railway rail train transit
ship boat vessel marine
physician doctor clinician
cost price expense expensive budget
database datastore db sqlite
thread concurrent concurrency parallel simultaneous
lock locking mutex semaphore
water ocean sea aquatic
climate weather forecast
dog canine puppy
cat feline kitten
bug error defect problem exception
save write commit persist durable
copy duplicate clone replica
connect network connection socket
queue backlog pending
encrypt encryption cipher
compress compression compact packing
function routine method procedure
code programming software
energy power electricity battery
""".strip().splitlines()
_ALIASES = {word: group.split()[0] for group in _GROUPS for word in group.split()}
_CAMEL = re.compile(r"(?<=[a-z0-9])(?=[A-Z])")
_WORD = re.compile(r"[^\W_]+", re.UNICODE)


def terms(text: str) -> list[str]:
    return _WORD.findall(_CAMEL.sub(" ", text).casefold())


class Portable:
    """Signed feature hashing with explicit synonym groups. No learned weights."""

    dimensions = 384
    fingerprint = "portable-concepts-v1/384"

    def encode(self, texts: list[str]) -> np.ndarray:
        output = np.zeros((len(texts), self.dimensions), np.float32)
        for row, text in zip(output, texts, strict=True):
            weights: dict[str, float] = {}
            for word in terms(text):
                if word in {
                    "the",
                    "an",
                    "a",
                    "on",
                    "in",
                    "with",
                    "of",
                    "and",
                    "it",
                    "to",
                    "for",
                    "is",
                    "or",
                    "from",
                    "how",
                }:
                    continue
                weights[word] = 1.0
                if word in _ALIASES:
                    weights["=" + _ALIASES[word]] = 1.7
            for token, weight in (weights or {text: 1.0}).items():
                bits = int.from_bytes(
                    hashlib.blake2s(token.encode(), digest_size=8).digest(), "little"
                )
                for shift in (0, 24):
                    idx = (bits >> shift) & 0xFFFFFF
                    row[(idx >> 1) % self.dimensions] += weight if idx & 1 else -weight
            if not row.any():
                row[0] = 1
        return output
