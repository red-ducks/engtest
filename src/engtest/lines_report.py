"""
Count physical Python and Markdown lines without loading project modules.
"""

import ast
import io
import os
import subprocess
import sys
import tokenize
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path

from engtest.reporting import terminal_label

SUFFIXES = {".py", ".md"}


@dataclass(frozen=True)
class Counts:
    total: int = 0
    code: int = 0
    comments: int = 0
    blank: int = 0
    docs: int = 0


def count_python(source: str) -> Counts:
    """
    Identify docstrings by syntax and comment-only lines by token position.
    """
    tree = ast.parse(source)
    compile(tree, "<source>", "exec", dont_inherit=True)  # Validate scope without executing code.
    lines = io.StringIO(source, newline=None).readlines()
    comments = {
        token.start[0]
        for token in tokenize.generate_tokens(io.StringIO(source, newline=None).readline)
        if token.type == tokenize.COMMENT and not token.line[: token.start[1]].strip()
    }
    for node in ast.walk(tree):
        if not isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        if ast.get_docstring(node, clean=False) is None:
            continue
        comments.update(_docstring_lines(node.body[0], lines))
    blank = sum(not line.strip() for line in lines)
    return Counts(len(lines), len(lines) - blank - len(comments), len(comments), blank)


def _docstring_lines(doc: ast.stmt, lines: list[str]) -> set[int]:
    """
    Exclude blanks and lines shared with executable statements.
    """
    first, last = doc.lineno, doc.end_lineno or doc.lineno
    # AST columns are UTF-8 byte offsets. Keep code sharing either boundary.
    prefix = lines[first - 1].encode()[: doc.col_offset].strip()
    suffix = lines[last - 1].encode()[doc.end_col_offset :].strip().lstrip(b";").strip()
    if prefix:
        first += 1
    if suffix and not suffix.startswith(b"#"):
        last -= 1
    return {n for n in range(first, last + 1) if lines[n - 1].strip()}


def _count(path: Path) -> Counts:
    """
    Respect Python coding cookies and read Markdown as UTF-8.
    """
    if path.suffix.lower() == ".py":
        with tokenize.open(path) as stream:
            return count_python(stream.read())
    text = path.read_text(encoding="utf-8-sig")
    if "\0" in text:
        raise ValueError("unexpected NUL in Markdown")
    lines = io.StringIO(text).readlines()
    blank = sum(not line.strip() for line in lines)
    return Counts(total=len(lines), blank=blank, docs=len(lines) - blank)


def _files(root: Path, single: bool, errors: list[str]) -> list[Path]:
    """
    Use Git's index and exclusions inside a worktree, including for explicit files.
    """
    directory = root.parent if single else root
    command = ["git", "--literal-pathspecs", "ls-files", "-z", "--cached", "--others", "--exclude-standard"]
    if single:
        command.extend(["--", root.name])
    try:
        result = subprocess.run(
            command, check=False, cwd=directory, capture_output=True, timeout=10, env={**os.environ, "LC_ALL": "C"}
        )
    except FileNotFoundError:
        _require_non_git_directory(directory)
        return _walk(root, single, errors)
    if result.stderr.startswith(b"fatal: not a git repository"):
        return _walk(root, single, errors)
    if result.returncode:
        raise ValueError(os.fsdecode(result.stderr).strip() or "Git could not list files")
    if result.stderr:
        errors.append(os.fsdecode(result.stderr).strip())
    return sorted({directory / os.fsdecode(name) for name in result.stdout.split(b"\0") if name})


def _require_non_git_directory(directory: Path) -> None:
    """
    Detect worktree metadata when Git is unavailable.
    """
    for parent in (directory, *directory.parents):
        if (parent / ".git").is_file() or (parent / ".git/HEAD").exists():
            raise ValueError("Git is required to apply worktree exclusions") from None


def _walk(root: Path, single: bool, errors: list[str]) -> list[Path]:
    """
    Walk an extracted project without following directory links.
    """
    print("Scanning without Git ignore rules.", file=sys.stderr)
    if single:
        return [root]
    files = []
    for base, dirs, names in os.walk(root, onerror=lambda exc: errors.append(str(exc))):
        dirs[:] = sorted(name for name in dirs if name != ".git")
        files.extend(Path(base) / name for name in names)
    return sorted(files)


def _label(root: Path, file: Path) -> str:
    """
    Prefer working-directory paths for project files.
    """
    return file.relative_to(root).as_posix() if file.is_relative_to(root) else file.as_posix()


def report_lines(root: Path, path: Path | None = None) -> int:
    """
    Preserve valid rows when some files cannot be read or parsed.
    """
    target = root / path if path is not None else root
    errors: list[str] = []
    try:
        if target.resolve(strict=True) != Path(os.path.abspath(target)):
            raise ValueError("symbolic links are unsupported")
        target = target.resolve()
        single = not target.is_dir()
        if single and target.suffix.lower() not in SUFFIXES:
            raise ValueError("expected a Python or Markdown file")
        candidates = _files(target, single, errors)
    except (ValueError, OSError, RuntimeError, subprocess.TimeoutExpired) as exc:
        print(terminal_label(f"{target}: {exc}"), file=sys.stderr)
        return 2

    files = _read_files(root, candidates, errors)
    if single and not files and not errors:
        errors.append(f"{target}: ignored or not a regular file")
    _display(files, path is None)
    for error in errors:
        print(terminal_label(error), file=sys.stderr)
    return 2 if errors else 0


def _read_files(root: Path, candidates: list[Path], errors: list[str]) -> dict[str, Counts]:
    """
    Skip links including tracked directories replaced by symlinks.
    """
    files = {}
    for file in candidates:
        if file.suffix.lower() not in SUFFIXES:
            continue
        label = _label(root, file)
        try:
            if not file.is_symlink() and file.resolve() == file and file.is_file():
                files[label] = _count(file)
        except (OSError, ValueError, SyntaxError, RuntimeError, tokenize.TokenError, LookupError) as exc:
            errors.append(f"{label}: {exc}")
    return files


def _sum(rows: list[Counts]) -> Counts:
    """
    Combine disjoint file counts.
    """
    return Counts(
        sum(row.total for row in rows),
        sum(row.code for row in rows),
        sum(row.comments for row in rows),
        sum(row.blank for row in rows),
        sum(row.docs for row in rows),
    )


def _directory_totals(files: dict[str, Counts]) -> dict[str, Counts]:
    """
    Group files by top-level directory, keeping root files together.
    """
    groups = defaultdict(list)
    for name, counts in files.items():
        directory, slash, _ = name.partition("/")
        groups[directory + "/" if slash else "."].append(counts)
    return {name: _sum(rows) for name, rows in groups.items()}


def _row(label: str, counts: Counts) -> None:
    """
    Keep numeric columns together before potentially long paths.
    """
    print(
        f"{counts.total:7} {counts.code:7} {counts.comments:8} {counts.blank:7} {counts.docs:7}  {terminal_label(label)}"
    )


def _display(files: dict[str, Counts], overview: bool) -> None:
    """
    Rank rows by physical size and break ties by path.
    """
    print("  Total    Code Comments   Blank    Docs  Path")
    _row("Project" if overview else "Total", _sum(list(files.values())))
    if overview:
        totals = _directory_totals(files)
        print("\nDirectories")
        for name in sorted(totals, key=lambda name: (-totals[name].total, name)):
            _row(name, totals[name])
    print("\nLargest files" if overview else "\nFiles")
    names = sorted(files, key=lambda name: (-files[name].total, name))
    for name in names[:10] if overview else names:
        _row(name, files[name])
