"""
Exercise the public test data API using the suite's own Test Data.
"""

from pathlib import Path

from engtest import data


def test_loads_local_json_and_explicit_shared_data() -> None:
    assert data.json("users.payload") == [{"name": "Zoë", "active": True}]
    assert data.shared.json("shared-users.json") == ["Ada", "Grace"]


def test_loads_text_bytes_csv_and_toml() -> None:
    assert data.text(Path("users.payload")) == '[{"name": "Zoë", "active": true}]\n'
    assert data.bytes("users.payload") == b'[{"name": "Zo\xc3\xab", "active": true}]\n'
    assert data.csv("transactions.csv") == [
        {"merchant": "Books, Inc.", "amount": "18"},
        {"merchant": "Cafe\nAnnex", "amount": "5"},
    ]
    assert data.toml("parser.toml") == {"parser": {"strict": True, "version": 2}}
