"""Sources: where skills are brought in from, recorded as `[[compostskills.source]]`."""

from dataclasses import asdict, dataclass
from typing import Literal, get_args

from compostskills.errors import Refusal
from compostskills.manifest import Manifest, field

TABLE = "source"
Kind = Literal["local", "github"]
KINDS = get_args(Kind)


@dataclass(frozen=True)
class Source:
    name: str
    kind: Kind
    repo: str | None
    version: str | None
    license: str
    copyright: str | None


def _from(m: Manifest, item: dict) -> Source:
    kind = field(m, TABLE, item, "kind")
    if kind not in KINDS:
        raise Refusal(f"The manifest {m.path} has a source of unknown kind '{kind}'.")
    return Source(
        name=field(m, TABLE, item, "name"),
        kind=kind,
        repo=item.get("repo"),
        version=item.get("version"),
        license=item.get("license", "unknown"),
        copyright=item.get("copyright"),
    )


def all(m: Manifest) -> list[Source]:  # noqa: A001 - the interface names it `all`
    return [_from(m, item) for item in m.items(TABLE)]


def get(m: Manifest, name: str) -> Source:
    for source in all(m):
        if source.name == name:
            return source
    raise Refusal(f"No source named '{name}'.")


def taken(name: str) -> Refusal:
    return Refusal(f"A source named '{name}' is already recorded. Choose another name.")


def add(m: Manifest, s: Source) -> None:
    if any(existing.name == s.name for existing in all(m)):
        raise taken(s.name)
    m.append(TABLE, asdict(s))


def set_version(m: Manifest, name: str, version: str) -> None:
    """Record that source `name` is now at `version`."""
    m.replace(
        TABLE,
        [
            item | {"version": version} if field(m, TABLE, item, "name") == name else item
            for item in m.items(TABLE)
        ],
    )
