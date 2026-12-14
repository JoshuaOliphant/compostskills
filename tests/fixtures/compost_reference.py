"""compost's own `pile.toml` and `pile.py`, copied unedited from one compost version.

`tests/fixtures/compost/` holds the copies (with `claude_config.py`, which `pile.py` imports,
and compost's MIT LICENSE); `VERSION` there names the compost version they came from. They are
reference material: the round trip and parity tests check compostskills against them.
"""

from pathlib import Path

COMPOST_FIXTURE_DIR = Path(__file__).parent / "compost"
COMPOST_FIXTURE_VERSION = (COMPOST_FIXTURE_DIR / "VERSION").read_text().strip()
