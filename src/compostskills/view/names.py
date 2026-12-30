"""What the page calls the parts of a skill: a heading by its own name, a file by its path."""

import re

from compostskills.sections import FILE_PREFIX, FRONTMATTER, INTRO, is_file, is_heading


def listed(names: list[str]) -> str:
    return " and ".join(filter(None, [", ".join(names[:-1]), names[-1]]))


def named(key: str, keys: set[str]) -> str:
    """A part's own name. A heading's key is the headings it is under and its own, joined, with a
    number when the skill has that name there already. (So a heading that reads "Step #2", in a
    skill with a "Step", is told as another "Step".)"""
    if key == FRONTMATTER:
        return "Name and description"
    if key == INTRO:
        return "Opening words"
    if is_file(key):
        return key.removeprefix(FILE_PREFIX)
    if (found := _REPEAT.fullmatch(key)) and found[1] in keys:
        key = found[1]
    if cuts := _cuts(key, keys):
        key = key[cuts[-1] + 3 :]
    # a heading named like one of those above keeps its mark in its key, to be told from it
    reserved = key[2:] in (FRONTMATTER, INTRO) or key[2:].startswith(FILE_PREFIX)
    name = key[2:] if key.startswith("# ") and reserved else key
    return name or "A heading with no words"


def depth(key: str, keys: set[str]) -> int:
    """How many headings of the skill a heading is under."""
    return len(_cuts(key, keys)) if is_heading(key) else 0


def _cuts(key: str, keys: set[str]) -> list[int]:
    """Where the name of each heading that `key` is under ends in it; the last is the nearest."""
    return [i for i in range(len(key)) if key.startswith(" > ", i) and key[:i] in keys]


# As `sections` numbers a name that repeats: from #2, so any other number is the author's own
_REPEAT = re.compile(r"(.*) #([2-9]|[1-9][0-9]{1,5})", re.DOTALL)
