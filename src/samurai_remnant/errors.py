"""Errors the exporters raise, each carrying the exit code ``fsr-extract`` uses for it.

Exit codes: 0 ok, 1 unexpected error, 2 bad command line (set by Click), 3-6 below.
"""


class FsrError(RuntimeError):
    """Base class of the expected failures; ``exit_code`` is what the command line exits with."""

    exit_code = 1


class GameNotFound(FsrError):
    """The game folder was not found, or is not a Fate/Samurai Remnant install."""

    exit_code = 3


class DlcMissing(FsrError):
    """The Digital Artbook & Soundtrack DLC is not installed in the game folder."""

    exit_code = 4


class ExportError(FsrError):
    """The export cannot run (no ffmpeg, nothing to export) or ffmpeg failed."""

    exit_code = 5


class BadArchive(FsrError):
    """A game archive holds data the readers refuse: corrupt, truncated or tampered with."""

    exit_code = 6
