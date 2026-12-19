"""What every command receives: where compostskills keeps things, the user's home, and output."""

import io
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import TextIO


@dataclass(frozen=True)
class Context:
    home: Path
    user_home: Path
    env: Mapping[str, str]
    out: TextIO
    err: TextIO
    manifest_path: Path | None = None  # set by `--manifest`; None means `<home>/pile.toml`
    # Where a command reads a person's answer; empty unless the CLI hands it the terminal.
    inp: TextIO = field(default_factory=io.StringIO)

    @classmethod
    def from_env(
        cls,
        env: Mapping[str, str],
        out: TextIO,
        err: TextIO,
        *,
        manifest_path: Path | None = None,
        inp: TextIO | None = None,
    ) -> "Context":
        user_home = Path(env["HOME"]) if env.get("HOME") else Path.home()
        home_override = env.get("COMPOSTSKILLS_HOME")
        home = Path(home_override) if home_override else user_home / ".compostskills"
        return cls(
            home=home,
            user_home=user_home,
            env=env,
            out=out,
            err=err,
            manifest_path=manifest_path,
            inp=inp if inp is not None else io.StringIO(),
        )
