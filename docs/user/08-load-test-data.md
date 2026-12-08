---
title: Load test data from files
---

Put local data in a `testdata/` directory beside the Test File. Put common
data in `tests/testdata/` and load it through `data.shared`.

```text
tests/
    parser/
        test_parser.py
        testdata/
            users.json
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
