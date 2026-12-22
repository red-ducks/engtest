---
title: Test a command-line app
---

Call `cli.run` inside a test. Pass each argument separately, including
arguments with spaces. Reuse [one temporary directory](04-load-test-data.md#work-in-a-temporary-directory)
to test a workflow. Try this with Git installed.

```python
from engtest import cli, data


def test_track_file():
    """
    Check that Git tracks the named file.
    """
    root = data.tempdir()
    (root / "Buy milk").touch()

    assert cli.run("git", "init", cwd=root).exit_code == 0
    assert cli.run("git", "add", "Buy milk", cwd=root).exit_code == 0
    result = cli.run("git", "ls-files", cwd=root)

    assert result.exit_code == 0
    assert result.stdout == "Buy milk\n"
    assert result.stderr == ""
```

Each call starts a process without a shell. A nonzero exit returns a
`cli.Result` too. Both streams are UTF-8 text with invalid bytes replaced.

- Pass `stdin="yes\n"` for text input. The default reads from the null device.
- Pass `env={"MODE": "test", "TOKEN": None}` to set or remove inherited
  variables for this command only.
- Set `timeout` in seconds (default 10, positive and finite). A timeout
  stops the process and raises `subprocess.TimeoutExpired`. On POSIX,
  Engtest also stops its process group. Launch errors propagate.

The [failure trace](06-run-diagnostics.md) saves the last ten `commands`
in order, with abbreviated arguments, working directory, exit code,
timeout flag and up to 4,096 characters per stream. Temporary directories
are cleaned up as usual. Input and environment settings are omitted from
command records. Check arguments, output, source and test locals for secrets
before sharing traces.

[Automatic selection](01-select-tests.md) reruns these cases because
Engtest cannot see which files a subprocess uses. Run coverage is partial.
