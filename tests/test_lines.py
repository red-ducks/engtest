"""
Check physical counts and line reports without running project code.
"""

import shutil
import subprocess
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
from pathlib import Path
from unittest.mock import patch

from engtest import data, param
from engtest.lines_report import Counts, count_python, report_lines

FIXTURES = Path(__file__).parent / "data/lines"


# --- Helpers ---


def create_empty_files(directory: Path, letters: str) -> None:
    """
    Create tied Markdown files in the given order.
    """
    for letter in letters:
        (directory / f"{letter}.md").touch()


def report(root: Path, path: Path | None = None) -> tuple[int, list[str], str]:
    """
    Capture printable rows independently of column padding.
    """
    out, err = StringIO(), StringIO()
    with redirect_stdout(out), redirect_stderr(err):
        status = report_lines(root, path)
    return status, [" ".join(row.split()) for row in out.getvalue().splitlines() if row], err.getvalue()


# --- Tests ---


def test_python_lines() -> None:
    """
    Count real docstrings as comments and preserve mixed lines and string content.
    """
    source = '''"""module

    docs"""
# comment
x = "#"  # inline
class A:
    "class"
    async def f(self): "method"
    def g(self):
        """function"""
        return """literal
# still a string"""'''

    assert count_python(source) == Counts(total=12, code=6, comments=5, blank=1)


def test_overview() -> None:
    """
    Include new files and tracked exceptions to ignores, grouping root files separately.
    """
    root = data.tempdir()
    shutil.copytree(FIXTURES, root, dirs_exist_ok=True)
    (root / "guide.txt").rename(root / "guide.md")
    (root / "src/module.txt").rename(root / "src/module.py")
    subprocess.run(["git", "init", "-q"], cwd=root, check=True)
    subprocess.run(["git", "add", "guide.md"], cwd=root, check=True)
    (root / "ignore.txt").rename(root / ".gitignore")
    (root / "ignored.md").touch()
    (root / "build").mkdir()
    (root / "build/output.py").touch()
    (root / "loop.py").symlink_to("loop.py")
    (root / "link.py").symlink_to(root / "src/module.py")

    status, rows, errors = report(root)

    assert status == 0
    assert not errors
    assert rows == [
        "Total Code Comments Blank Docs Path",
        "4 1 0 1 2 Project",
        "Directories",
        "3 0 0 1 2 .",
        "1 1 0 0 0 src/",
        "Largest files",
        "3 0 0 1 2 guide.md",
        "1 1 0 0 0 src/module.py",
    ]


def test_drill_down() -> None:
    """
    Keep all tied rows in path order and report invalid input alongside valid files.
    """
    root = data.tempdir()
    src = root / "src"
    src.mkdir()
    create_empty_files(src, "kjihgfedcba")
    shutil.copy(FIXTURES / "syntax.txt", src / "bad.py")
    shutil.copy(FIXTURES / "invalid.txt", src / "return.py")
    shutil.copy(FIXTURES / "invalid-utf8.txt", src / "binary.md")
    (root / "outside.py").touch()
    (src / "escape").symlink_to(root, target_is_directory=True)

    status, rows, errors = report(root, Path("src"))

    assert status == 2
    assert "src/return.py" in errors
    assert "Git" in errors
    assert "src/bad.py" in errors
    assert "src/binary.md" in errors
    assert [row.split()[-1] for row in rows[3:]] == [f"src/{letter}.md" for letter in "abcdefghijk"]


def test_overview_limit() -> None:
    """
    Limit the overview while retaining all files in totals and escaping control characters.
    """
    root = data.tempdir()
    create_empty_files(root, "abcdefghijk")
    shutil.copy(FIXTURES / "guide.txt", root / "large\nfile.md")

    _, rows, _ = report(root)

    assert rows[1] == "3 0 0 1 2 Project"
    assert rows[5] == r"3 0 0 1 2 large\nfile.md"
    assert len(rows[5:]) == 10
    assert rows[-1].endswith("i.md")


# --- Failures ---


@param("other.txt", "expected")
@param("missing.py", "No such file")
@param("link.md", "symbolic")
def test_invalid_path(name: str, reason: str) -> None:
    """
    Explain unsupported, missing and linked targets.
    """
    root = data.tempdir()
    (root / "other.txt").touch()
    (root / "link.md").symlink_to(root / "other.txt")

    status, _, errors = report(root, Path(name))

    assert status == 2
    assert name in errors
    assert reason in errors


def test_without_git() -> None:
    """
    Inspect extracted projects even when the Git executable is missing.
    """
    root = data.tempdir()
    shutil.copy(FIXTURES / "guide.txt", root / "guide.md")

    with patch.dict("os.environ", PATH=""):
        status, rows, errors = report(root)

    assert status == 0
    assert "Git" in errors
    assert rows[-1] == "3 0 0 1 2 guide.md"
