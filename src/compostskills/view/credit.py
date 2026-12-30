"""Where a skill came from and under what license, in words."""

import re

from compostskills.license import MIT_BY_NAME, NONE_FOUND
from compostskills.sources import Source
from compostskills.view.names import listed


def credit(name: str, source: Source | None) -> tuple[str, str]:
    """What the page says of the source called `name`: that name, then its license. `source` is its
    record, or None when it has been taken out of pile.toml by hand."""
    if source is None:
        return name, _NO_LICENSE
    if source.repo is None:
        return name, "A folder on this computer"
    told = _license(source.license)
    if source.copyright and told != _NO_LICENSE:
        told += f", {_copyright(source.copyright)}"
    return name, told if name == source.repo else f"From {source.repo}. {told}"


_NO_LICENSE = "No license found"
_UNRECOGNIZED = re.compile(r"unrecognized \(see (.+)\)")


def _license(recorded: str) -> str:
    """The license as `license.detect` records it, in words."""
    if recorded in (NONE_FOUND, "unknown"):
        return _NO_LICENSE
    names = ["MIT" if name == MIT_BY_NAME else name for name in recorded.split(" and ")]
    files = [found[1] for name in names if (found := _UNRECOGNIZED.fullmatch(name))]
    known = [name for name in names if not _UNRECOGNIZED.fullmatch(name)]
    if not known:
        return f"Its license is in {listed(files)}"
    told = f"{listed(known)} license{'' if len(known) == 1 else 's'}"
    return f"{told}, and see {listed(files)}" if files else told


def _copyright(notice: str) -> str:
    """ "Copyright (c) 2026 Somebody" as "© 2026 Somebody"."""
    whose = re.sub(r"^(copyright\b|\(c\)|©|[\s:,])+", "", notice, flags=re.IGNORECASE)
    return f"© {whose}"
