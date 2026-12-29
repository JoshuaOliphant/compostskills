"""Random cases: skill files as strange as people's, and the commands that work on them.

Most lines are ordinary, so most cases get past the first command; the rest are what has gone
wrong before, here or in tools like this one.
"""

import tempfile
from pathlib import Path
from typing import Any

from hypothesis import strategies as st

from tests.fuzz.play import SKILL


def _one_of(*strategies: st.SearchStrategy[Any]) -> st.SearchStrategy[Any]:
    """Each as likely as it is often listed. `st.one_of` drops one it already has, and takes a
    `one_of` inside it apart, so what is listed twice there is no likelier."""
    return st.sampled_from(range(len(strategies))).flatmap(strategies.__getitem__)


def _often(times: int, strategy: st.SearchStrategy[Any]) -> list[st.SearchStrategy[Any]]:
    return [strategy] * times


_TITLES = ["S", "S", "T", "U", "S > T", "S #2", "intro", "frontmatter", "file:a.txt", "", "-s"]
_ODD_TITLES = ["S ##", "é", '"q"', "S\\n", "\x7f", "S\u2028T", "\udcff", "S\rT", "\ufeff"]
_heads = st.builds(
    lambda level, title: f"{'#' * level} {title}",
    st.integers(1, 3),
    _one_of(*_often(2, st.sampled_from(_TITLES)), st.sampled_from(_ODD_TITLES)),
)
_text = st.sampled_from(["@", "@", "@", "", "", "  @ ", "- @"])
_odd_text = st.sampled_from(
    ["---", "```", "~~~", "````", "``` py", "   ", "@\udcff", "@\x0c@", "@\r@", "@\u2028", "@\x00"]
)
_ends = st.sampled_from(["\n", "\n", "\n", "\n", "\n", "\r\n", ""])
line = st.builds(str.__add__, _one_of(_text, *_often(2, _heads), _odd_text), _ends)
_whole = st.sampled_from(["\n", "\n", "\n", "\r\n"])
_plain_lines = st.lists(
    st.builds(str.__add__, _one_of(_text, _heads), st.just("\n")), min_size=1, max_size=6
)
_front = ["---\n", "name: x\n", "---\n"]
_PLAIN_TITLES = ["Ask first", "Build", "Check", "Deploy", "Explain", "Finish"]
_said = st.lists(st.sampled_from(["@\n", "@\n", "- @\n", "\n"]), min_size=1, max_size=3)
# Headings all different and of one level, which is what most skills have and what every check
# has to be able to judge. The failures known in stranger ones would hide any found there.
_ordinary = st.lists(st.sampled_from(_PLAIN_TITLES), min_size=1, max_size=4, unique=True).flatmap(
    lambda titles: st.tuples(*(_said for _ in titles)).map(
        lambda parts: [
            line
            for title, said in zip(titles, parts, strict=True)
            for line in [f"## {title}\n", *said]
        ]
    )
)
_sections = st.lists(
    st.builds(
        lambda level, title, said: [f"{'#' * level} {title}\n", *said],
        st.integers(1, 3),
        st.sampled_from(["S", "T", "U", "V"]),
        _said,
    ),
    min_size=1,
    max_size=4,
).map(lambda parts: [line for part in parts for line in part])
_skill = _one_of(*_often(3, _ordinary), _sections).map(lambda lines: _front + lines)
doc = _one_of(  # mostly a skill as people write them
    *_often(5, _skill),
    st.builds(lambda lines: _front + lines, _plain_lines),
    _plain_lines,
    st.lists(line, max_size=8),
)


def _tells_case_apart() -> bool:
    """Whether this computer's disk can hold both SKILL.md and skill.md; a Mac's usually can't."""
    with tempfile.TemporaryDirectory() as folder:
        Path(folder, SKILL).touch()
        return not Path(folder, SKILL.lower()).exists()


FILES = ["a.txt", "a.txt", "run.sh", "scripts/x.py", "NOTICE"]
_ODD_FILES = [
    "scripts", "a.txt/b", "é.txt", "sp ace.txt", "-dash", "new\nline",
    *([SKILL.lower()] if _tells_case_apart() else []), "sub/SKILL.md",
    ".compostskills.json", "x #2", "intro", "a.txt ",
]  # fmt: skip
path = _one_of(*_often(2, st.sampled_from(FILES)), st.sampled_from(_ODD_FILES))
_any_path = _one_of(*_often(3, st.just(SKILL)), path)
body = st.lists(line, max_size=3)
where = st.integers(0, 12)


def _row(*parts: Any) -> st.SearchStrategy[list[Any]]:
    return st.tuples(*(p if isinstance(p, st.SearchStrategy) else st.just(p) for p in parts)).map(
        list
    )


_plain_edit = _one_of(  # to one section of SKILL.md, or to a file
    *_often(2, _row("say", st.just(SKILL), where, _said)),
    *_often(
        2,
        _row(
            "grow",
            st.just(SKILL),
            where,
            st.builds(
                lambda title, said: [f"## {title}\n", *said],
                st.sampled_from([*_PLAIN_TITLES, "Gather", "Hand over", "Investigate"]),
                _said,
            ),
        ),
    ),
    _row("lose", st.just(SKILL), where),
    _row("file", st.sampled_from(FILES), st.lists(st.just("@\n"), max_size=2), st.booleans()),
)
_odd_edit = _one_of(
    *_often(2, _row("add", _any_path, where, line)),
    _row("set", _any_path, where, line),
    _row("cut", _any_path, where),
    _row("file", path, body, st.booleans()),
    _row("file", SKILL, doc, st.booleans()),
    _row("runs", _any_path),
    _row("drop", _any_path),
)
edit = _one_of(*_often(2, _plain_edit), _odd_edit)


def _edits(at_least: int, at_most: int) -> st.SearchStrategy[list[Any]]:
    """Mostly all plain ones, or an ordinary skill wouldn't stay one for long."""
    plain = st.lists(_plain_edit, min_size=at_least, max_size=at_most)
    return _one_of(*_often(3, plain), st.lists(edit, min_size=at_least, max_size=at_most))


edits = _edits(1, 4)
which = st.integers(0, 5)
rule = _row(
    "rule", which, st.sampled_from(["adopt", "adopt", "adopt", "adapt", "ignore"]), st.booleans()
)
fault = st.sampled_from(["full", "stop", "kill"])
# A plain ruling touches files 8 times, one with --replace 15, an install --replace 33.
moment = _one_of(*_often(3, st.integers(1, 8)), st.integers(1, 16), st.integers(1, 35))
ruling = _one_of(  # usually all goes well; now and then it is cut, or another one starts
    *_often(4, rule),
    *_often(2, _row("cut", fault, moment, rule)),
    *_often(2, _row("cut", fault, moment, _row("rule", 0, "adopt", True))),
    _row("during", st.integers(1, 6), rule, _one_of(rule, _row("status"))),
)
command = _one_of(
    _row("status"),
    *_often(2, rule),
    _row("advance"),
    _row("remix"),
    _row("link", edits),
    _row("install", which, st.booleans()),
    _row("lineage", which),
)
writes = _one_of(
    _row("status"), rule, _row("advance"), _row("remix"), _row("install", which, st.booleans())
)
person = _one_of(*_often(2, _row("edit", which, edits)), command)
_clash = st.builds(
    # The person and upstream both work near one place, which is where text gets lost.
    lambda rel, at, mine, theirs, said, more: (
        [[mine, rel, at, *(["@\n"] if mine != "cut" else [])], *more],
        [[theirs, rel, at + said, *(["@\n"] if theirs != "cut" else [])]],
    ),
    _any_path,
    where,
    st.sampled_from(["add", "set", "set", "cut"]),
    st.sampled_from(["add", "set", "set", "cut"]),
    st.integers(0, 1),
    _edits(0, 1),
)
_settle = st.sampled_from(["adopt", "adapt", "ignore"]).map(lambda ruling: [["settle", ruling]])
_updates = st.builds(
    # The usual week: upstream moves, the person has edited, they look and rule on some cards.
    # Now and then upstream's move is back to a version it had before.
    lambda who, both, theirs, back, rules, end: [
        ["edit", who, both[0]],
        ["upstream", both[1] + theirs] if back is None else ["back", back],
        ["status"],
        *rules,
        *end,
    ],
    which,
    _clash,
    _edits(0, 2),
    _one_of(*_often(2, st.none()), st.integers(0, 3)),
    st.lists(ruling, max_size=5),
    _one_of(*_often(2, _settle), st.just([["advance"]]), st.just([])),
)
_untouched = st.builds(
    # Nobody edits, every card is adopted: the remix has to end up as upstream has it.
    lambda theirs, back, order: [
        ["upstream", theirs] if back is None else ["back", back],
        ["status"],
        *order,
        ["settle", "adopt"],
    ],
    edits,
    _one_of(*_often(2, st.none()), st.integers(0, 3)),
    st.lists(_row("rule", which, "adopt", st.booleans()), max_size=4),
)
_cut_short = st.builds(
    # A ruling that changes the remix, stopped part way.
    lambda mine, theirs, fault, at, replace: [
        *([["edit", 0, mine]] if replace else []),
        ["upstream", theirs],
        ["status"],
        ["cut", fault, at, ["rule", 0, "adopt", replace]],
    ],
    _edits(1, 2),
    _edits(1, 2),
    fault,
    moment,
    st.booleans(),
)
_installs = st.builds(
    # Installed, changed in place, then installed again: with --replace, or stopped without it.
    lambda who, hand, again: [["install", who, False], ["edit_installed", who, hand], again],
    which,
    edits,
    _one_of(
        _row("install", which, st.booleans()),
        *_often(2, _row("cut", fault, moment, _row("install", which, st.booleans()))),
    ),
)
_trouble = _one_of(
    *_often(3, _row("cut", fault, moment, writes)),
    *_often(2, _row("during", st.integers(1, 6), writes, writes)),
    _row("twice", command),
    _row("back", st.integers(0, 3)),
    _row("edit_installed", which, edits),
    _row("upstream", edits),
)
_months = st.lists(
    # Several weeks of it, each settled: what an earlier week left behind can spoil a later one.
    st.builds(
        lambda theirs, back, mine, ruling: [
            *([["edit", 0, mine]] if mine else []),
            ["upstream", theirs] if back is None else ["back", back],
            ["status"],
            ["settle", ruling],
        ],
        _edits(1, 2),
        _one_of(st.none(), st.integers(0, 2)),
        _one_of(*_often(2, st.none()), _edits(1, 1)),
        st.sampled_from(["adopt", "adopt", "adapt", "ignore"]),
    ),
    min_size=3,
    max_size=6,
)
_mixed = st.lists(
    _one_of(
        *_often(2, _updates),
        _untouched,
        _cut_short,
        _installs,
        person.map(lambda s: [s]),
        *_often(2, _trouble.map(lambda s: [s])),
    ),
    min_size=1,
    max_size=5,
)
_steps = _one_of(*_often(2, _mixed), _months).map(
    lambda groups: [step for group in groups for step in group]
)

cases = st.fixed_dictionaries(
    {
        "skill": st.builds(
            lambda main, runs, others: {SKILL: [main, runs], **others},
            doc,
            st.booleans(),
            st.dictionaries(path, _row(body, st.booleans()), max_size=3),
        ),
        "steps": _steps,
    },
    optional={"shared_manifest": st.just(True)},
)
