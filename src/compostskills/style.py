"""Color for a person reading at a terminal, and plain text for pipes, files, agents and --json.

`NO_COLOR` (any value but empty) turns color off, as no-color.org asks; `FORCE_COLOR` (any value
but empty or 0) turns it on, for a terminal the check can't see.
"""

from compostskills.context import Context

_CODES = {"bold": "1", "dim": "2", "red": "31", "green": "32", "yellow": "33", "cyan": "36"}


def wanted(ctx: Context) -> bool:
    """Whether what `ctx.out` shows a person should be in color."""
    if ctx.env.get("NO_COLOR"):
        return False
    if ctx.env.get("FORCE_COLOR", "0") not in ("", "0"):
        return True
    isatty = getattr(ctx.out, "isatty", None)
    return bool(isatty and isatty())


def paint(on: bool, text: str, *styles: str) -> str:
    """`text` in `styles` (bold, dim, red, green, yellow, cyan) when `on`; as it is otherwise."""
    if not on or not styles or not text:
        return text
    codes = ";".join(_CODES[s] for s in styles)
    return f"\033[{codes}m{text}\033[0m"
