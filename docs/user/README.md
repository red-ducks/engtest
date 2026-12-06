# User docs

engtest runs ordinary test functions that use standard Python `assert`
statements. It requires Python 3.11 or newer.

## Run tests

From an engtest checkout, run `uv sync --locked` to install the command. A
test can be as simple as this function in `test_math.py`.

```python
def test_addition():
    assert 1 + 2 == 3
```

Run the full suite, one file, or one function from the project root.

```sh
uv run engtest
uv run engtest test_math.py
uv run engtest test_math.py::test_addition
```

engtest searches for `test_*.py` files recursively, skipping hidden
directories, virtual environments, `__pycache__`, and directory symlinks.
It calls locally defined, synchronous, non-generator functions whose names
start with `test_` and passes them no arguments.

Each result includes a `path::function` identifier and duration. Pass the
printed seed with `--seed` to replay the order for the same selection and
Python version. Import errors include tracebacks, and tests in other files
still run.

| Exit code | Meaning |
| --- | --- |
| 0 | At least one test ran and all passed. |
| 1 | One or more tests failed. |
| 2 | Discovery failed or the command line was invalid. |
| 5 | No tests matched. |

Discovery errors take precedence over test failures.

See the [glossary](../GLOSSARY.md) for shared terminology or return to the
[documentation index](../README.md).
