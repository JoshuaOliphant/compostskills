"""Take the README's picture of the page that `compostskills view` saves.

Run `uv run python -m scripts.picture` from the repo's folder. It brings in the invented skills of
`tests/sample.py`, in a throwaway home and with no network, runs `view` on them, opens the page in
Chrome (or the browser `COMPOSTSKILLS_TEST_CHROME` names) and writes `docs/view.png`. Give it a
folder, and it saves the page there too, with a picture for each of a laptop and a phone, in light
and dark.
"""

import io
import os
import sys
import tempfile
from pathlib import Path

from playwright.sync_api import Browser, sync_playwright
from tests import sample
from tests.conftest import FILE_UPSTREAMS, CliResult

from compostskills.cli import main

README = Path(__file__).resolve().parent.parent / "docs" / "view.png"


def saved(folder: Path) -> Path:
    """The sample's page, made by the commands a person would run."""
    home, upstreams = folder / "home", folder / "upstreams"
    env = {
        "HOME": str(folder),
        "PATH": os.environ["PATH"],
        "COMPOSTSKILLS_HOME": str(home),
        "COMPOSTSKILLS_GITHUB_BASE": f"file://{upstreams}",
        **FILE_UPSTREAMS,
    }

    def run(*argv: str, **_: object) -> CliResult:
        out, err = io.StringIO(), io.StringIO()
        code = main(list(argv), env=env, stdout=out, stderr=err, stdin=io.StringIO())
        return CliResult(code, out.getvalue(), err.getvalue())

    sample.make(run, upstreams, folder, home)
    assert run("view").code == 0
    return home / "skills.html"


def take(browser: Browser, page: Path, to: Path, *, wide: bool = True, scheme: str) -> None:
    size = {"width": 1200, "height": 760} if wide else {"width": 390, "height": 844}
    window = browser.new_context(viewport=size, device_scale_factor=2, color_scheme=scheme)
    tab = window.new_page()
    tab.goto(page.as_uri() + ("" if wide else "#skill-bug-hunt"))
    tab.screenshot(path=to)
    window.close()


def pictures(more: Path | None) -> None:
    chrome = os.environ.get("COMPOSTSKILLS_TEST_CHROME")
    with tempfile.TemporaryDirectory() as folder, sync_playwright() as p:
        page = saved(Path(folder))
        browser = p.chromium.launch(
            executable_path=chrome, channel=None if chrome else "chrome", args=["--no-sandbox"]
        )
        take(browser, page, README, scheme="light")
        if more:
            more.mkdir(parents=True, exist_ok=True)
            (more / "skills.html").write_bytes(page.read_bytes())
            for scheme in ("light", "dark"):
                take(browser, page, more / f"laptop-{scheme}.png", scheme=scheme)
                take(browser, page, more / f"phone-{scheme}.png", wide=False, scheme=scheme)
        browser.close()


if __name__ == "__main__":
    pictures(Path(sys.argv[1]) if len(sys.argv) > 1 else None)
