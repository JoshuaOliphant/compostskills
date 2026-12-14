"""Sources: where skills are brought in from, recorded as `[[compostskills.source]]`."""

from dataclasses import asdict, dataclass
from typing import Literal

from compostskills.errors import Refusal
from compostskills.manifest import Manifest

TABLE = "source"


@dataclass(frozen=True)
class Source:
    name: str
    kind: Literal["local", "github"]
    repo: str | None
    version: str | None
    license: str
    copyright: str | None


def _from(item: dict) -> Source:
    return Source(
        name=item["name"],
        kind=item["kind"],
        repo=item.get("repo"),
        version=item.get("version"),
        license=item.get("license", "unknown"),
        copyright=item.get("copyright"),
    )


def all(m: Manifest) -> list[Source]:  # noqa: A001 - the interface names it `all`
    return [_from(item) for item in m.items(TABLE)]


def get(m: Manifest, name: str) -> Source:
    for source in all(m):
        if source.name == name:
            return source
    raise Refusal(f"No source named '{name}'.")


def add(m: Manifest, s: Source) -> None:
    if any(existing.name == s.name for existing in all(m)):
        raise Refusal(f"A source named '{s.name}' is already recorded. Choose another name.")
    m.append(TABLE, asdict(s))
