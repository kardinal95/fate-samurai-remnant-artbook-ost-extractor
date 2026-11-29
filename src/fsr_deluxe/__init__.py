"""Export the Fate/Samurai Remnant Digital Artbook & Soundtrack DLC from an installed game."""

from collections.abc import Callable

__version__ = "0.1.0"

# Progress callback used by the exporters: (item number from 1, item count, item name).
Progress = Callable[[int, int, str], None]
