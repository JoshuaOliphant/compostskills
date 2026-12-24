"""Random cases: skill files as strange as people's, and the commands that work on them.

Most lines are ordinary, so most cases get past the first command; the rest are what has gone
wrong before, here or in tools like this one.
"""

from typing import Any

from hypothesis import strategies as st

from tests.fuzz.play import SKILL

_TITLES = ["S", "S", "T", "U", "S > T", "S #2", "intro", "frontmatter", "file:a.txt", "", "-s"]
_ODD_TITLES = ["S ##", "é", '"q"', "S\\n", "\x7f", "S\u2028T", "\udcff", "S\rT", "\ufeff"]
_heads = st.builds(
    lambda level, title: f"{'#' * level} {title}",
    st.integers(1, 3),
    st.one_of(st.sampled_from(_TITLES), st.sampled_from(_TITLES), st.sampled_from(_ODD_TITLES)),
)
_text = st.sampled_from(["@", "@", "@", "", "", "  @ ", "- @"])
_odd_text = st.sampled_from(
    ["---", "```", "~~~", "````", "``` py", "   ", "@\udcff", "@\x0c@", "@\r@", "@\u2028", "@\x00"]
)
_ends = st.sampled_from(["\n", "\n", "\n", "\n", "\n", "\r\n", ""])
line = st.builds(str.__add__, st.one_of(_text, _heads, _heads, _odd_text), _ends)
_whole = st.sampled_from(["\n", "\n", "\n", "\r\n"])
_plain_lines = st.lists(
    st.builds(str.__add__, st.one_of(_text, _heads), st.just("\n")), min_size=1, max_size=6
)
_front = ["---\n", "name: x\n", "---\n"]
_sections = st.lists(
    st.builds(
        lambda level, title, said: [f"{'#' * level} {title}\n", *said],
        st.integers(1, 3),
        st.sampled_from(["S", "T", "U", "V"]),
        st.lists(st.sampled_from(["@\n", "@\n", "\n"]), min_size=1, max_size=2),
    ),
    min_size=1,
    max_size=4,
).map(lambda parts: [line for part in parts for line in part])
_skill = st.builds(lambda lines: _front + lines, _sections)
doc = st.one_of(  # mostly a skill as people write them
    _skill,
    _skill,
    _skill,
    st.builds(lambda lines: _front + lines, _plain_lines),
    _plain_lines,
    st.lists(line, max_size=8),
)

FILES = ["a.txt", "a.txt", "run.sh", "scripts/x.py", "NOTICE"]
_ODD_FILES = [
    "scripts", "a.txt/b", "é.txt", "sp ace.txt", "-dash", "new\nline", "skill.md", "sub/SKILL.md",
    ".compostskills.json", "x #2", "intro", "a.txt ",
]  # fmt: skip
path = st.one_of(st.sampled_from(FILES), st.sampled_from(FILES), st.sampled_from(_ODD_FILES))
_any_path = st.one_of(st.just(SKILL), st.just(SKILL), st.just(SKILL), path)
body = st.lists(line, max_size=3)
where = st.integers(0, 12)


def _row(*parts: Any) -> st.SearchStrategy[list[Any]]:
    return st.tuples(*(p if isinstance(p, st.SearchStrategy) else st.just(p) for p in parts)).map(
        list
    )


edit = st.one_of(
    _row("add", _any_path, where, line),
    _row("add", _any_path, where, line),
    _row("set", _any_path, where, line),
    _row("cut", _any_path, where),
    _row("file", path, body, st.booleans()),
    _row("file", SKILL, doc, st.booleans()),
    _row("runs", _any_path),
    _row("drop", _any_path),
)
edits = st.lists(edit, min_size=1, max_size=4)
which = st.integers(0, 5)
rule = _row(
    "rule", which, st.sampled_from(["adopt", "adopt", "adopt", "adapt", "ignore"]), st.booleans()
)
fault = st.sampled_from(["full", "stop", "kill"])
ruling = st.one_of(  # usually all goes well; now and then it is cut, or another one starts
    rule,
    rule,
    rule,
    rule,
    _row("cut", fault, st.integers(1, 8), rule),
    _row(
        "cut", st.sampled_from(["stop", "kill"]), st.integers(1, 8), _row("rule", 0, "adopt", True)
    ),
    _row("during", st.integers(1, 4), rule, rule),
)
command = st.one_of(
    _row("status"),
    rule,
    rule,
    _row("advance"),
    _row("remix"),
    _row("link", edits),
    _row("install", which, st.booleans()),
    _row("lineage", which),
)
person = st.one_of(_row("edit", which, edits), _row("edit", which, edits), command)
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
    st.lists(edit, max_size=1),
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
    st.lists(edit, max_size=2),
    st.one_of(st.none(), st.none(), st.integers(0, 3)),
    st.lists(ruling, max_size=5),
    st.one_of(_settle, _settle, st.just([["advance"]]), st.just([])),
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
    st.one_of(st.none(), st.none(), st.integers(0, 3)),
    st.lists(_row("rule", which, "adopt", st.booleans()), max_size=4),
)
_installs = st.builds(
    # Installed, changed in place, then installed again: with --replace, or stopped without it.
    lambda who, hand, again: [["install", who, False], ["edit_installed", who, hand], again],
    which,
    edits,
    st.one_of(
        _row("install", which, st.booleans()),
        _row("cut", fault, st.integers(1, 20), _row("install", which, st.booleans())),
    ),
)
_trouble = st.one_of(
    _row("cut", fault, st.integers(1, 14), command),
    _row("during", st.integers(1, 6), command, command),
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
        st.lists(edit, min_size=1, max_size=2),
        st.one_of(st.none(), st.integers(0, 2)),
        st.one_of(st.none(), st.none(), st.lists(edit, min_size=1, max_size=1)),
        st.sampled_from(["adopt", "adopt", "adapt", "ignore"]),
    ),
    min_size=3,
    max_size=6,
)
_mixed = st.lists(
    st.one_of(
        _updates,
        _untouched,
        _updates,
        _installs,
        person.map(lambda s: [s]),
        _trouble.map(lambda s: [s]),
        _trouble.map(lambda s: [s]),
    ),
    min_size=1,
    max_size=5,
)
_steps = st.one_of(_mixed, _mixed, _months).map(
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
