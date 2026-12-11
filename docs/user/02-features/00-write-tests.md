---
title: Write Engtest tests
---

Engtest discovers `test_*` functions in `test_*.py` files and runs them with
plain Python assertions. Check which Engtest version your project uses before
picking a helper. [Quickstart](../01-quickstart.md)

The data helpers, `--all`, and `engtest coverage` below are available on
`main`. With PyPI 0.1.1, use `@param`, ordinary Python for file setup, and
`uv run engtest` for a full run. [0.1.1 user guide](https://github.com/red-ducks/engtest/blob/v0.1.1/docs/user/README.md)

| When you need | Use | Details |
| --- | --- | --- |
| One scenario with simple inputs | A plain function, local values, and `assert`. | [Test concepts](../03-concepts/01-test-concepts.md) |
| The same assertion for several inputs | Stack `@param` rows so each input gets its own test result. | [Parameterize tests](03-parameterize-tests.md) |
| Checked-in input or expected output | Use `data.json()`, `data.text()`, or another loader for files in `testdata/` beside the test. Use `data.path()` when the code needs a path, and treat it as read-only. | [Load test data](04-load-test-data.md) |
| A case for each file or directory | Use `@param(data.files(...))` for paths or `@param(data.directories(...))` for directories with their own loaders. | [Generate rows from files or directories](04-load-test-data.md#run-one-test-case-per-file) |
| A writable workspace | Use `data.tempdir()` for an empty directory or pass a relative source path to copy from `testdata/`. Engtest cleans up after the case. | [Temporary directories](04-load-test-data.md#work-in-a-temporary-directory) |

Save this as `test_example.py`.

```python
from engtest import param


@param("Ada", "Ada")
@param(" Ada ", "Ada")
def test_strip_name(raw, expected):
    """
    Trim surrounding whitespace.
    """
    assert raw.strip() == expected
```

On `main`, save this as `test_settings.py` and put `{"enabled": true}` in
`testdata/settings.json` beside it.

```python
from engtest import data


def test_defaults():
    """
    Read the checked-in settings.
    """
    assert data.json("settings.json") == {"enabled": True}


def test_edit_settings():
    """
    Keep edits in the working copy.
    """
    settings = data.tempdir("settings.json") / "settings.json"

    settings.write_text('{"enabled": false}', encoding="utf-8")

    assert settings.read_text(encoding="utf-8") == '{"enabled": false}'
    assert data.json("settings.json") == {"enabled": True}
```

Run `uv run engtest test_example.py` from the project root. On `main`,
run `uv run engtest --all` for the full suite and `uv run engtest coverage`
to read coverage from the saved run. [Select tests](01-select-tests.md) ·
[Inspect coverage](08-line-coverage.md) · [Engtest contributor checks](../../dev/02-checks.md)
