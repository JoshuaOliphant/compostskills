"""Writing a file whole or not at all, and the hidden names used on the way."""

import os
import stat
import tempfile
from pathlib import Path

# A folder that is being filled, or set aside while its replacement moves in. Each lives beside
# its target, in the folder a person is told about when writing there fails.
INCOMING = ".incoming-"
OUTGOING = ".outgoing-"


def replace_whole(path: Path, data: bytes, mode: int | None = None) -> None:
    """Write `data` to `path` in one step: a file beside it, then moved over it.

    A link at `path` is followed, so the link stays and its target changes. The file keeps its
    mode, or takes `mode` when given, or 0o644 when it is new. An OSError names the folder the
    file was to go into, not the hidden file written on the way.
    """
    target = path.resolve()
    target.parent.mkdir(parents=True, exist_ok=True)
    if mode is None:
        mode = stat.S_IMODE(target.stat().st_mode) if target.exists() else 0o644
    try:
        fd, temp = tempfile.mkstemp(prefix=f".{target.name}.", dir=target.parent)
    except OSError as error:
        raise OSError(error.errno, error.strerror, str(target.parent)) from error
    try:
        with os.fdopen(fd, "wb") as out:
            out.write(data)
        os.chmod(temp, mode)
        os.replace(temp, target)
    except BaseException as error:
        Path(temp).unlink(missing_ok=True)
        if isinstance(error, OSError) and error.errno is not None:
            raise OSError(error.errno, error.strerror, str(target.parent)) from error
        raise


def write_new(path: Path, data: bytes) -> None:
    """Write `data` to a file in a folder being filled; an OSError names the file."""
    try:
        path.write_bytes(data)
    except OSError as error:
        raise OSError(error.errno, error.strerror, str(path)) from error


def shown_path(path: str) -> str:
    """`path` as a person is told it: a hidden folder being filled is shown as its parent."""
    parts = Path(path).parts
    for i, part in enumerate(parts):
        if part.startswith((INCOMING, OUTGOING)):
            return str(Path(*parts[:i])) if i else "."
    return path
