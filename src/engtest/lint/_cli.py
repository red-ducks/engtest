"""
Select project lint rules and report their findings.
"""

import importlib
import inspect
import io
import json
import os
import sys
import tokenize
from collections.abc import Iterator
from dataclasses import asdict
from pathlib import Path

from libcst import ParserSyntaxError

from engtest.capture import capture_output
from engtest.lint import LintRule, Violation, _check_rules, _is_rule
from engtest.lint._settings import LintSettings, load_settings
from engtest.module_loading import load_module_from_path, prepend_import_path
from engtest.reporting import assertion_lines, source_location


def run_lint(target: Path | None, json_output: bool) -> int:
    """
    Run the lint CLI and map violations and execution errors to its exit codes.
    """
    if not __debug__:
        print("Python optimization disables assert statements", file=sys.stderr)
        return 2

    root = Path.cwd()
    config = root / "pyproject.toml"
    try:
        settings = load_settings(config)
    except (OSError, TypeError, ValueError) as exc:
        print(f"{config}: {exc}", file=sys.stderr)
        return 2

    violations, errors, file_count = _check_targets(root, target, settings)
    if json_output:
        report = {"violations": [asdict(item) for item in violations], "errors": errors}
        print(json.dumps(report))
    else:
        _report(violations, errors, file_count)
    return 2 if errors else int(bool(violations))


def _check_targets(
    root: Path,
    explicit_target: Path | None,
    settings: LintSettings,
) -> tuple[list[Violation], list[str], int | None]:
    """
    Check each selected Python file once with the project's loaded rules.
    """
    errors: list[str] = []
    violations: list[Violation] = []
    with prepend_import_path(root), capture_output():
        project = _load_rules(root, settings.references, errors)
        rules = settings.rules(project)
        if not rules:
            return [], errors, None
        targets = [explicit_target] if explicit_target is not None else map(Path, settings.paths)
        excluded = tuple(Path(os.path.abspath(root / path)) for path in settings.excludes)
        files: set[Path] = set()
        for target in targets:
            files.update(_source_files(root / target, excluded, errors))
        for file in sorted(files):
            violations.extend(_check_file(root, file, rules, errors))
    return violations, errors, len(files)


def _check_file(root: Path, file: Path, rules: list[LintRule], errors: list[str]) -> list[Violation]:
    """
    Decode Python source and attach file locations to source or rule errors.
    """
    label = source_location(root, str(file), None)
    try:
        content = file.read_bytes()
        encoding, _ = tokenize.detect_encoding(io.BytesIO(content).readline)
        return _check_rules(rules, content.decode(encoding), label, errors)
    except ParserSyntaxError as exc:
        location = f"{label}:{exc.raw_line}:{exc.raw_column + 1}"
        errors.append(f"{location}: {exc.message}")
    except (OSError, SyntaxError, UnicodeError) as exc:
        errors.append(f"{label}: {type(exc).__name__}: {exc}")
    return []


def _load_rules(root: Path, references: list[str] | None, errors: list[str]) -> list[LintRule]:
    """
    Load configured rules or discover them when no list is supplied.
    """
    if references is None:
        return _discover_rules(root, errors)

    rules = []
    for reference in dict.fromkeys(references):
        module, separator, name = reference.partition(":")
        try:
            if not separator or not module or not name.isidentifier():
                raise ValueError("expected module:function")
            function = getattr(importlib.import_module(module), name)
            if not _is_rule(function):
                raise TypeError("expected a function declared with @rule")
            rules.append(function)
        except (Exception, SystemExit) as exc:  # noqa: BLE001 - report user import errors
            errors.append(f"{reference}: {type(exc).__name__}: {exc}")
    return rules


def _discover_rules(root: Path, errors: list[str]) -> list[LintRule]:
    """
    Find decorated rules declared in the default project rule module.
    """
    rule_file = "lint/rules.py"
    path = root / rule_file
    try:
        if path.is_file():
            module = load_module_from_path(path, name="lint.rules")
            rules = dict.fromkeys(
                value
                for value in vars(module).values()
                if inspect.isfunction(value) and value.__module__ == module.__name__ and _is_rule(value)
            )
            return sorted(rules, key=lambda function: function.__name__)
    except (Exception, SystemExit) as exc:  # noqa: BLE001 - report user import errors
        errors.append(f"{rule_file}: {type(exc).__name__}: {exc}")
    return []


def _source_files(target: Path, excluded: tuple[Path, ...], errors: list[str]) -> Iterator[Path]:
    """
    Walk Python sources while respecting exclusions and skipping nested environments.
    """
    target = Path(os.path.abspath(target))
    if _excluded(target, excluded):
        return
    if target.is_file() and target.suffix == ".py":
        yield target
        return
    if not target.is_dir():
        errors.append(f"{target}: expected a Python file or directory")
        return

    yield from _walk_sources(target, excluded, errors)


def _walk_sources(target: Path, excluded: tuple[Path, ...], errors: list[str]) -> Iterator[Path]:
    """
    Prune excluded directories before inspecting Python files in the tree.
    """
    for dirname, subdirs, files in os.walk(target, onerror=lambda exc: errors.append(str(exc))):
        directory = Path(dirname)
        if directory != target and "pyvenv.cfg" in files:
            subdirs.clear()
            continue
        subdirs[:] = [
            name
            for name in subdirs
            if not name.startswith(".") and name != "__pycache__" and not _excluded(directory / name, excluded)
        ]
        yield from _python_files(directory, files, excluded)


def _python_files(directory: Path, files: list[str], excluded: tuple[Path, ...]) -> Iterator[Path]:
    """
    Yield regular Python files in one directory after applying exclusions.
    """
    for name in files:
        file = directory / name
        if file.suffix == ".py" and not _excluded(file, excluded) and file.is_file():
            yield file


def _excluded(path: Path, excluded: tuple[Path, ...]) -> bool:
    """
    Determine whether a path is itself excluded or below an excluded directory.
    """
    return any(path.is_relative_to(entry) for entry in excluded)


def _report(violations: list[Violation], errors: list[str], file_count: int | None) -> None:
    """
    Render findings and errors, then print the summary for the lint run.
    """
    for item in violations:
        _report_violation(item)
    for error in errors:
        print(f"ERROR {error}", file=sys.stderr)
    if violations or errors:
        print(f"FAIL: {len(violations)} lint violations, {len(errors)} errors")
    elif file_count is None:
        print("SKIP: no lint rules enabled")
    else:
        print(f"PASS: checked {file_count} Python files")


def _report_violation(item: Violation) -> None:
    """
    Print one finding with its source location and assertion details.
    """
    label = f" ({item.function})" if item.function else ""
    print(f"FAIL {item.rule_name} {item.path}:{item.line}:{item.column}{label}")
    if item.assertion is not None:
        print("\n".join(assertion_lines(item.assertion, item.message)))
    elif item.message:
        print(f"  AssertionError: {item.message}")
    else:
        print("  AssertionError")
