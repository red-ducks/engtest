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

Run the full suite, a directory, one file, or one function from the project root.

```sh
uv run engtest
uv run engtest tests/unit
uv run engtest test_math.py
uv run engtest test_math.py::test_addition
```

engtest searches for `test_*.py` files recursively from the working directory
or the directory you select. It skips hidden directories, virtual environments,
`__pycache__`, and directory symlinks during that search. You can explicitly
select one of those directories as the starting point. engtest calls locally
defined, synchronous, non-generator functions whose names start with `test_`.

Use `*` in the function name to select a group of tests in one file. Quote the
target so the shell passes the `*` to engtest.

```sh
uv run engtest 'test_math.py::test_add*'
```

Each `*` matches zero or more characters, and matching is case-sensitive.
Use `test_math.py::*` to select every test function in that file. A matching
parameterized function runs every valid row.

## Read test output

A successful run prints one line.

```text
PASS: 128 tests passed in 1.24s
```

Failed runs show counts, the Seed and replay command, and a concise block for
each failed Test Case. Use the replay command from the same working directory
and with the same Python version to reproduce the Test Case order.

```text
FAIL: 127 passed, 1 failed in 1.32s
Seed: 48291
Replay: engtest --seed 48291
FAIL tests/test_cart.py::test_apply_discount
  Location: tests/test_cart.py:42
  Assertion: assert total == 90
  Expected: 90
  Actual: 100
  Trace: .engtest/runs/run-abc123/f001.json
```

When available, assertion diagnostics show both operands of a simple equality
check using source literals or names bound when the assertion failed.
Exceptions from a helper also show the call site in the Test Function.
Discovery Errors appear on stderr. Tests from other files still run.

The trace path is relative to the working directory. Its JSON includes the
complete traceback, structured exception details, captured test output, and
local variable representations. The neighboring `run.json` records the
original selection, Seed, Python version, execution order, and captured
discovery output. Each invocation gets its own directory. Add `.engtest/`
to the project's Git ignore rules.

| Exit code | Meaning |
| --- | --- |
| 0 | At least one test ran and all passed. |
| 1 | One or more tests failed. |
| 2 | Discovery failed, the command line was invalid, or diagnostics could not be saved. |
| 5 | No tests matched. |

Discovery errors take precedence over test failures.

## Run a test with several inputs

Use one `@param(...)` decorator per set of positional arguments.

```python
from engtest import param


@param(1, 2, 3)
@param(2, 3, 5)
@param(0, 0, 0)
def test_add(a: int, b: int, expected: int):
    assert a + b == expected
```

`uv run engtest test_math.py::test_add` runs all three rows. Results use IDs
such as `test_math.py::test_add[0]`. Indices count from the top decorator,
starting at zero. The seed determines the execution order.

An invalid row reports a discovery error with its row ID. Valid rows still
run. A test without `@param` runs once with no arguments and uses the
`path::function` ID.

See the [glossary](../GLOSSARY.md) for shared terminology or return to the
[documentation index](../README.md).
