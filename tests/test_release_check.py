"""scripts/release-check decides whether a push to main publishes (OLI-479), against a stand-in
PyPI on localhost that answers with a chosen status for each version."""

import os
import subprocess
import threading
from collections.abc import Callable, Iterator
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parent.parent / "scripts" / "release-check"

# version -> the status the stand-in PyPI answers for /pypi/<name>/<version>/json
ANSWERS = {"1.0.0": 200, "1.1.0": 404, "1.2.0": 503}


class StandInPyPI(BaseHTTPRequestHandler):
    def do_GET(self) -> None:
        name, version = self.path.split("/")[2:4]
        status = ANSWERS[version] if name == "demo" else 418
        self.send_response(status)
        self.end_headers()

    def log_message(self, format: str, *args: object) -> None:
        pass


@pytest.fixture
def pypi() -> Iterator[str]:
    server = HTTPServer(("127.0.0.1", 0), StandInPyPI)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{server.server_port}"
    server.shutdown()


Check = Callable[[str], subprocess.CompletedProcess[str]]


@pytest.fixture
def check(tmp_path: Path, pypi: str) -> Check:
    def run(version: str) -> subprocess.CompletedProcess[str]:
        (tmp_path / "pyproject.toml").write_text(
            f'[project]\nname = "demo"\nversion = "{version}"\n'
        )
        env = {**os.environ, "PYPI_BASE": pypi, "GITHUB_OUTPUT": str(tmp_path / "out")}
        return subprocess.run(
            [str(SCRIPT)], cwd=tmp_path, env=env, capture_output=True, text=True, timeout=60
        )

    return run


@pytest.mark.parametrize(
    ("version", "publish"),
    [
        pytest.param("1.1.0", "true", id="unpublished-version-publishes"),
        pytest.param("1.0.0", "false", id="published-version-skips"),
    ],
)
def test_release_check_decides_from_pypi(
    check: Check, tmp_path: Path, version: str, publish: str
) -> None:
    result = check(version)
    assert result.returncode == 0, result.stderr
    expected = f"version={version}\npublish={publish}\n"
    assert result.stdout == expected
    assert (tmp_path / "out").read_text() == expected


def test_release_check_fails_when_pypi_cannot_say(check: Check, tmp_path: Path) -> None:
    result = check("1.2.0")
    assert result.returncode == 1
    assert "PyPI answered 503 for demo 1.2.0" in result.stderr
    assert not (tmp_path / "out").exists()
