"""
Create isolated projects and launch the installed command.
"""

import contextlib
import os
import pathlib
import subprocess
import sys
import tempfile
from collections.abc import Generator


@contextlib.contextmanager
def temporary_project() -> Generator[pathlib.Path, None, None]:
    with tempfile.TemporaryDirectory() as directory:
        yield pathlib.Path(directory)


def write(root: pathlib.Path, path: str, *sources: str) -> None:
    file = root / path
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_text("\n".join(sources), encoding="utf-8")


def run_engtest(root: pathlib.Path, *args: str) -> subprocess.CompletedProcess[str]:
    executable = pathlib.Path(sys.executable).with_name(
        "engtest.exe" if os.name == "nt" else "engtest"
    )
    return subprocess.run(
        [executable, *args],
        cwd=root,
        capture_output=True,
        text=True,
        timeout=10,
        check=False,
    )
