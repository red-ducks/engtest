"""
Exercise the public test data API using the suite's own Test Data.
"""

from pathlib import Path

from engtest import Case, data, param


def test_loads_local_json_and_explicit_shared_data() -> None:
    assert data.json("users.payload") == [{"name": "Zoë", "active": True}]
    assert data.shared.json("shared-users.json") == ["Ada", "Grace"]


@param(data.files("files/**/*.txt"))
def test_file_parameter(path: Path) -> None:
    assert path.read_text(encoding="utf-8").strip() == path.stem


@param(data.directories("cases/**"))
def test_directory_parameter(case: Case) -> None:
    numbers = case.json("input.json")
    assert isinstance(numbers, list)
    assert sum(int(str(number)) for number in numbers) == case.json("expected.json")


def test_loads_text_bytes_csv_and_toml() -> None:
    assert data.text(Path("users.payload")) == '[{"name": "Zoë", "active": true}]\n'
    assert data.bytes("users.payload") == b'[{"name": "Zo\xc3\xab", "active": true}]\n'
    assert data.csv("transactions.csv") == [
        {"merchant": "Books, Inc.", "amount": "18"},
        {"merchant": "Cafe\nAnnex", "amount": "5"},
    ]
    assert data.toml("parser.toml") == {"parser": {"strict": True, "version": 2}}
