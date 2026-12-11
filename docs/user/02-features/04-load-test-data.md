---
title: Load test data from files
aliases:
  - ../load-test-data.html
---

Put files in **`testdata/` beside the test file**. For example, save
`{"enabled": true}` in `testdata/settings.json` and this in `test_settings.py`.

```python
from engtest import data, param


def test_defaults():
    """
    Check the saved default.
    """
    assert data.json("settings.json") == {"enabled": True}
```

Run `uv run engtest test_settings.py`. The examples below can go in the same file.

## Choose a loader

| Method | Returns |
| --- | --- |
| `path(name)` | Absolute `Path` to an existing file |
| `text(name)` | String |
| `bytes(name)` | Raw bytes |
| `json(name)` | Parsed JSON value |
| `csv(name)` | List of dictionaries keyed by header, with string values |
| `toml(name)` | Parsed TOML dictionary |

- **Local** — `data.text("input.txt")` uses the active test file's
  `testdata/`, even inside a helper.
- **Shared** — `data.shared.text("input.txt")` uses `testdata/` under
  the nearest enclosing `tests/` directory.
- **Paths** — Use relative names without `..`. Each lookup stays in its
  own directory. Invalid paths raise `TestDataError`.
- **Format** — The method determines the parser, regardless of extension.
  Text and CSV default to UTF-8 and accept `encoding=`. CSV requires unique,
  nonempty headers and matching row widths.

## Work in a temporary directory

Treat checked-in files as read-only. Edit a copy during the test.

```python
def test_edit_settings():
    """
    Keep the original settings intact.
    """
    copy = data.tempdir("settings.json") / "settings.json"

    copy.write_text('{"enabled": false}', encoding="utf-8")

    assert copy.read_text(encoding="utf-8") == '{"enabled": false}'
    assert data.json("settings.json") == {"enabled": True}
```

Each call returns a fresh writable `Path`. With no argument, the directory
is empty. A local file keeps its name. A local directory contributes its
contents directly. Copied trees must contain only regular files and directories.
Engtest cleans up after each case, even on failure.

## Run one Test Case per file

```python
@param(data.files("*.json"))
def test_json_file(path):
    """
    Check that each JSON file has content.
    """
    assert path.read_bytes().strip()
```

Each match supplies a `Path`. Select one by its exact label.

```sh
uv run engtest 'test_settings.py::test_json_file[settings.json]'
```

## Run one Test Case per directory

Put `{"enabled": true}` in `testdata/cases/basic/settings.json`.
With the imports above, this collects `test_settings_group[basic]`.

```python
@param(data.directories("cases/*"))
def test_settings_group(case):
    """
    Check each group's settings.
    """
    assert case.json("settings.json")["enabled"] is True
```

Each `Case` offers the six loaders relative to its directory.

**Glob rules** apply to both examples. Pass the glob alone to `@param`.
Engtest sorts local matches during discovery. Labels omit the fixed prefix,
so `valid/**/*.json` can produce `nested/basic.json`. A trailing `**`
searches recursively. Duplicate labels or no matches of the requested kind
cause discovery errors.

[Run diagnostics](06-run-diagnostics.md) list original file paths in `data_files`.
