---
title: Run your first test
---

Use **Python 3.11+** with assertions enabled. From your
[uv](https://docs.astral.sh/uv/getting-started/installation/) project root,
install the latest release with `uv add --dev engtest`.

To follow the development version of this guide, install from GitHub with
`uv add --dev git+https://github.com/red-ducks/engtest.git@main`.

Use `uv run engtest --version` to check the installed version.
Check the source in `uv.lock` to see where your installed build came from.

Run `uv run engtest --help` for options and examples. For command-specific
help, use `uv run engtest lint -h` or `uv run engtest coverage -h`.

Working in the Engtest repository? Use [checkout setup](../dev/01-setup.md).

## Run one test

Save as `test_math.py`.

```python
def test_addition():
    """
    Check a simple sum.
    """
    assert 1 + 2 == 3
```

```sh
uv run engtest test_math.py
```

Expect one passing test. The duration varies.

```text
PASS: 1 test passed in 0.03s
```

Run `uv run engtest --all` for the full suite.

[Write Engtest tests](02-features/00-write-tests.md) ·
[Select tests](02-features/01-select-tests.md) ·
[Test concepts](03-concepts/01-test-concepts.md)

## Terminal output and tab completion

Test runs and coverage reports use colour automatically in interactive
terminals. When both output streams are interactive, a temporary line on
standard error shows Discovery and selection, then the number of results
received out of the selected Test Cases.

Redirected streams, CI, `NO_COLOR` and recognised agent sessions
(including Codex, Claude Code and Cursor Agent) get plain text. If an agent
uses a terminal without identifying itself, set `ENGTEST_OUTPUT=plain` in its
environment.

For optional tab completion, run `uv run engtest --install-completion`
once and restart your shell. Specify `--shell bash`, `--shell zsh` or
`--shell fish` if detection fails. This installs completion for the
`engtest` command and may update `.bashrc` or `.zshrc`. Activate your
virtual environment to use `engtest` directly.

If Zsh completion is not enabled, add `autoload -Uz compinit && compinit`
to `.zshrc` after the installer’s `fpath` line.
