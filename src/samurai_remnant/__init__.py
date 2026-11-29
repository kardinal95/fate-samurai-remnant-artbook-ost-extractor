"""Export the Fate/Samurai Remnant Digital Artbook & Soundtrack DLC from an installed game."""

from typing import Protocol

__version__ = "0.1.1"


class Progress(Protocol):
    """Progress callback used by the exporters."""

    def __call__(self, index: int, total: int, name: str, /) -> None:
        """About to process item ``index`` (1-based) of ``total``, named ``name``."""
