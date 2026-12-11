"""
Exercise the public test data API using the suite's own Test Data.
"""

from pathlib import Path

from engtest import Case, TestDataError, data, param


def test_loads_local_json_and_explicit_shared_data() -> None:
    """
    Load local and explicitly shared JSON from their respective data roots.
    """
    assert data.json("users.payload") == [{"name": "Zoë", "active": True}]
    assert data.shared.json("shared-users.json") == ["Ada", "Grace"]


@param(data.files("files/**/*.txt"))
def test_file_parameter(path: Path) -> None:
    """
    Deliver each matched file path under its corresponding Parameter Row label.
    """
    assert path.read_text(encoding="utf-8").strip() == path.stem


@param(data.directories("cases/**"))
def test_directory_parameter(case: Case) -> None:
    """
    Read the data case and compare its total with the expected value.
    """
    numbers = case.json("input.json")
    assert isinstance(numbers, list)
    expected = case.json("expected.json")

    total = sum(int(str(number)) for number in numbers)

    assert total == expected


def test_loads_text_bytes_csv_and_toml() -> None:
    """
    Read text, bytes, CSV, and TOML using their loader-specific conversions.
    """
    assert data.text(Path("users.payload")) == '[{"name": "Zoë", "active": true}]\n'
    assert data.bytes("users.payload") == b'[{"name": "Zo\xc3\xab", "active": true}]\n'
    assert data.csv("transactions.csv") == [
        {"merchant": "Books, Inc.", "amount": "18"},
        {"merchant": "Cafe\nAnnex", "amount": "5"},
    ]
    assert data.toml("parser.toml") == {"parser": {"strict": True, "version": 2}}


@param("../test_loaders.py", "use a relative path")
@param("missing.txt", "could not copy test data")
def test_tempdir_rejects_invalid_sources(source: str, reason: str) -> None:
    """
    Missing and escaping paths report the requested source.
    """
    try:
        data.tempdir(source)
    except TestDataError as exc:
        message = str(exc)
    else:
        raise AssertionError(f"copied invalid temporary directory source {source!r}")

    assert repr(source) in message
    assert reason in message
