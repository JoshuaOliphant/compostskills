"""compost's own `pile.toml` and `pile.py`, copied unedited from one compost version.

`tests/fixtures/compost/` holds the copies (with `claude_config.py`, which `pile.py` imports,
and compost's MIT LICENSE); `VERSION` there names the compost version they came from. They are
reference material: the round trip and parity tests check compostskills against them.
"""

import importlib.util
import sys
from pathlib import Path
from types import ModuleType

COMPOST_FIXTURE_DIR = Path(__file__).parent / "compost"
COMPOST_FIXTURE_VERSION = (COMPOST_FIXTURE_DIR / "VERSION").read_text().strip()


def load_pile_py() -> ModuleType:
    """compost's `pile.py`, imported unedited, with `claude_config` beside it importable."""
    sys.path.insert(0, str(COMPOST_FIXTURE_DIR))
    try:
        spec = importlib.util.spec_from_file_location(
            "compost_pile", COMPOST_FIXTURE_DIR / "pile.py"
        )
        assert spec is not None and spec.loader is not None
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
    finally:
        sys.path.remove(str(COMPOST_FIXTURE_DIR))
    return module
