"""Write an export in a temporary folder and move it into place only once it is complete."""

from __future__ import annotations

import os
import shutil
import tempfile
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path


@contextmanager
def staged(dest: Path) -> Iterator[Path]:
    """Yield an empty folder to write ``dest``'s new contents into.

    When the block finishes, each file written there is moved to the same place under
    ``dest``, replacing a file of that name; other files already in ``dest`` are kept.
    When the block raises, nothing reaches ``dest``. The folder is created next to ``dest``,
    on the same drive, so the moves are renames.
    """
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = Path(tempfile.mkdtemp(prefix=f".{dest.name}.", suffix=".partial", dir=dest.parent))
    try:
        yield tmp
        for src in sorted(tmp.rglob("*")):
            if src.is_file():
                target = dest / src.relative_to(tmp)
                target.parent.mkdir(parents=True, exist_ok=True)
                os.replace(src, target)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


@contextmanager
def staged_file(dest: Path) -> Iterator[Path]:
    """Yield a temporary path next to ``dest`` to write; it replaces ``dest`` when the block
    finishes, and is deleted when the block raises."""
    dest.parent.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(prefix=f".{dest.name}.", suffix=".partial", dir=dest.parent)
    os.close(fd)
    tmp = Path(name)
    try:
        yield tmp
        os.replace(tmp, dest)
    finally:
        tmp.unlink(missing_ok=True)
