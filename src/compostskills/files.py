"""Writing a file whole or not at all."""

import os
import stat
import tempfile
from pathlib import Path


def replace_whole(path: Path, data: bytes, mode: int | None = None) -> None:
    """Write `data` to `path` in one step: a file beside it, then moved over it.

    A link at `path` is followed, so the link stays and its target changes. The file keeps its
    mode, or takes `mode` when given, or 0o644 when it is new.
    """
    target = path.resolve()
    target.parent.mkdir(parents=True, exist_ok=True)
    if mode is None:
        mode = stat.S_IMODE(target.stat().st_mode) if target.exists() else 0o644
    fd, temp = tempfile.mkstemp(prefix=f".{target.name}.", dir=target.parent)
    try:
        with os.fdopen(fd, "wb") as out:
            out.write(data)
        os.chmod(temp, mode)
        os.replace(temp, target)
    except BaseException:
        Path(temp).unlink(missing_ok=True)
        raise
