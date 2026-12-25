"""Export the Fate/Samurai Remnant Digital Artbook & Soundtrack DLC from an installed game."""

from typing import Protocol

__version__ = "0.1.3"


def count(n: int, noun: str) -> str:
    """``n`` with its noun: "1 page", "2 pages"."""
    return f"{n} {noun}" if n == 1 else f"{n} {noun}s"


class Progress(Protocol):
    """Progress callback used by the exporters."""

    def __call__(self, index: int, total: int, name: str, /) -> None:
        """About to process item ``index`` (1-based) of ``total``, named ``name``."""
