---
title: Load test data from files
aliases:
  - ../load-test-data.html
---

Put local data in a `testdata/` directory beside the Test File. Put common
data in `tests/testdata/` and load it through `data.shared`.

```text
tests/
    parser/
        test_parser.py
        testdata/
            users.json
            valid/
                basic.json
                unicode.json
            cases/
                nested/
                    input.json
                    expected.json
    testdata/
        shared_users.json
```

```python
from engtest import data


def test_users():
    users = data.json("users.json")
    assert isinstance(users, list)
    assert len(users) == 5


def test_shared_users():
    assert data.shared.json("shared_users.json") == ["Ada", "Grace"]
```

Local lookup starts at the directory beside the active Test File, even
when a helper calls the loader or you run Engtest from a different directory.
Shared lookup uses the nearest ancestor named `tests`. Each lookup uses
exactly one directory. Pass paths relative to that directory. Paths that
escape it cause a `TestDataError`.

| Method | Returns |
| --- | --- |
| `path(name)` | An absolute `Path` for an existing file |
| `text(name)` | A string, decoded as UTF-8 by default |
| `bytes(name)` | The raw file contents as `bytes` |
| `json(name)` | A parsed JSON value |
| `csv(name)` | A list of dictionaries mapping headers to string values |
| `toml(name)` | A dictionary of parsed TOML values |

The method determines how the file is read. For example,
`data.json("response.payload")` parses a JSON payload with a custom extension.
`text` and `csv` also accept an `encoding` keyword argument. CSV uses the
first row as the header and requires unique, nonempty column names and
matching record widths.

## Run one Test Case per file

```python
from pathlib import Path

from engtest import data, param


@param(data.files("valid/*.json"))
def test_parser(path: Path):
    assert parse(path.read_text(encoding="utf-8")).is_valid
```

Each match is a separate Test Case, such as `test_parser[basic.json]`.
Add a file under `valid/` to add a case. Select one by its exact label.

```sh
uv run engtest 'tests/parser/test_parser.py::test_parser[basic.json]'
```

Globs are relative to the local `testdata/` directory. A trailing `**`
matches entries recursively below that point. Each glob expands in sorted
path order during Discovery. Labels use the part of the path
below the fixed prefix of the glob. For `valid/**/*.json`, for example,
`valid/nested/basic.json` has the label `nested/basic.json`. A glob
without an entry of the requested kind produces a Discovery Error.

## Run one Test Case per directory

```python
from engtest import Case, data, param


@param(data.directories("cases/*"))
def test_transform(case: Case):
    result = transform(case.json("input.json"))
    assert result == case.json("expected.json")
```

A `Case` offers the same six loaders as `data`, all relative to its
matched directory. The example collects `test_transform[nested]`.
Supply each glob as the sole argument to its `@param` decorator. If
you stack decorators, each resulting row needs a distinct label.

The loaders open files for reading. On failure, the saved trace under
`.engtest/runs/` lists the resolved paths used by the Test Case in
`data_files`. This includes a file supplied by `data.files()` and
files resolved through a loader during the test.

## Work in a temporary directory

```python
from engtest import data


def test_project():
    root = data.tempdir("projects/sample")
    config = root / "config.toml"
    config.write_text("enabled = true\n", encoding="utf-8")
    assert config.is_file()
```

Each call returns a fresh, writable `Path`. Use `data.tempdir()` for an
empty directory. A source is relative to the local `testdata/` directory.
A file keeps its name. A directory's contents go directly into the new
root. Entries inside a copied tree must be regular files or directories.
Failure traces list the original files.

Call `data.tempdir()` while a Test Case is running. Engtest removes every
directory it created for that case when the case ends, even on failure.

[Inspect run diagnostics](06-run-diagnostics.md)
