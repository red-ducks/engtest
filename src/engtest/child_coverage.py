"""
Bind each opted-in child to the current worker's active Test Case.
"""

import contextlib
import dataclasses
import os
import pathlib
import sys
import tempfile
import threading
from collections.abc import Generator

from coverage import Coverage, CoverageData
from coverage.exceptions import CoverageException

_INTERPRETER = sys.executable


@dataclasses.dataclass(frozen=True)
class ChildCoverage:
    root: pathlib.Path
    collector: Coverage
    context: str

    def supports(self, argv: tuple[str, ...], cwd: str | os.PathLike[str]) -> bool:
        """
        Restrict the launcher to a direct project script in the worker interpreter.
        """
        if len(argv) < 2 or argv[0] != _INTERPRETER or argv[1].startswith("-"):
            return False
        if threading.current_thread() is not threading.main_thread() or Coverage.current() is not self.collector:
            return False
        if sys.flags.safe_path or os.getenv("PYTHONSAFEPATH") or any(k.startswith("COVERAGE_") for k in os.environ):
            return False
        path = pathlib.Path(cwd, argv[1])
        return path.suffix == ".py" and path.is_file() and path.resolve().is_relative_to(self.root)

    @contextlib.contextmanager
    def launch(self, argv: tuple[str, ...]) -> Generator[tuple[tuple[str, ...], pathlib.Path]]:
        """
        Allocate private evidence without setting inherited Coverage.py variables.
        """
        with tempfile.TemporaryDirectory() as temporary:
            launcher = pathlib.Path(__file__).with_name("_python_script.py")
            yield (argv[0], str(launcher), temporary, str(self.root), *argv[1:]), pathlib.Path(temporary)

    def merge(self, directory: pathlib.Path, pid: int, script: pathlib.Path) -> bool:
        """
        Copy arcs into the worker's current coverage context before its next switch.
        """
        try:
            child = CoverageData(basename=str(directory / str(pid)), read_only=True)
            child.read()
            if not child.has_arcs() or not child.lines(str(script.resolve())):
                return False
            arcs = {name: hits for name in child.measured_files() if (hits := child.arcs(name))}
            data = self.collector.get_data()
            previous = data.set_context(self.context)
            try:
                data.add_arcs(arcs)
            finally:
                data.set_context(previous)
        except (CoverageException, OSError, ValueError):
            return False
        return True
