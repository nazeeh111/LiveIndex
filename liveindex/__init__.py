"""Local, revision-consistent search."""

from .encoders import Encoder, Portable
from .ingest import detach, sync, verified_bytes
from .models import Conflict, Hit, Part, Results, Source, split
from .search import Index

__version__ = "0.1.0"

__all__ = [
    "Conflict",
    "Encoder",
    "Hit",
    "Index",
    "Part",
    "Portable",
    "Results",
    "Source",
    "detach",
    "split",
    "sync",
    "verified_bytes",
]
