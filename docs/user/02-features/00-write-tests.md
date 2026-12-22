---
title: Write Engtest tests
---

Define a synchronous, non-generator `test_*` function at module level in a
`test_*.py` file. Use ordinary `assert` statements. Engtest collects functions
defined in that file and skips imported functions.

| I need… | Use |
| --- | --- |
| One scenario | A function callable with no arguments |
| Several inputs | [One `@param` per row](03-parameterize-tests.md) |
| An expected exception | [`expect_error`](11-expect-errors.md) |
| A temporary change to a dependency | [`patch`](13-patch.md) |
| Assertions on printed output | [`capture`](14-capture.md) |
| A Python entry point in process | [`cli.invoke`](15-test-cli.md) |
| A real command-line app | [`cli.run`](15-test-cli.md) |
| Checked-in inputs or expected results | [`data.json`, `data.text` or `data.path`](04-load-test-data.md) |
| One result per file or directory | [`data.files` or `data.directories` with `@param`](04-load-test-data.md#run-one-test-case-per-file) |
| An empty workspace or writable copy | [`data.tempdir`](04-load-test-data.md#work-in-a-temporary-directory) |

## Try two inputs

Save as `test_example.py` and run `uv run engtest test_example.py`.
Expect two passing cases.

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

**Version check.** The example works on [PyPI 0.1.1](https://github.com/red-ducks/engtest/blob/v0.1.1/docs/user/README.md).
Use [GitHub main](../01-quickstart.md) for `data`, `expect_error`, `patch`, `capture`, `cli.run`, `cli.invoke`,
[`--all`](01-select-tests.md) and [coverage](08-line-coverage.md).

[Test concepts](../03-concepts/01-test-concepts.md) ·
[Engtest contributor checks](../../dev/02-checks.md)
