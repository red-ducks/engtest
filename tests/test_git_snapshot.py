import pathlib
import subprocess

from engtest import data
from engtest.git_snapshot import SnapshotError, read_git_snapshot, read_snapshot_bytes


def test_snapshot_distinguishes_staged_bytes_from_working_bytes() -> None:
    """
    A staged edit remains visible after reverting the working file.
    """
    root = data.tempdir()
    _git(root, "init", "-q")
    path = root / "tracked.txt"
    path.write_bytes(b"abc")
    _git(root, "add", "tracked.txt")
    original = read_git_snapshot(root)["tracked.txt"]

    path.write_bytes(b"working edit")
    assert read_git_snapshot(root)["tracked.txt"]["index"] == original["index"]
    assert read_git_snapshot(root)["tracked.txt"]["digest"] != original["digest"]
    _git(root, "add", "tracked.txt")
    path.write_bytes(b"abc")

    current = read_git_snapshot(root)["tracked.txt"]
    assert current["index"] != original["index"]
    assert current["digest"] == original["digest"]
    assert current["digest"] == ("ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad")


def test_snapshot_identifies_both_paths_of_a_rename_and_a_deletion() -> None:
    """
    Renamed and deleted paths remain distinguishable across Git states.
    """
    root = data.tempdir()
    _git(root, "init", "-q")
    (root / "original.txt").write_text("original", encoding="utf-8")
    (root / "deleted.txt").write_text("deleted", encoding="utf-8")
    _git(root, "add", ".")
    before = read_git_snapshot(root)

    _git(root, "mv", "original.txt", "renamed.txt")
    (root / "deleted.txt").unlink()
    snapshot = read_git_snapshot(root)
    _git(root, "add", "-u")
    staged_snapshot = read_git_snapshot(root)

    assert set(snapshot) == {"renamed.txt", "deleted.txt"}
    assert snapshot["renamed.txt"]["digest"] == before["original.txt"]["digest"]
    assert snapshot["deleted.txt"]["digest"] is None
    assert snapshot["deleted.txt"]["index"] == before["deleted.txt"]["index"]
    assert set(staged_snapshot) == {"renamed.txt"}


def test_snapshot_respects_git_ignore_and_omits_generated_cache_files() -> None:
    """
    Capture Git-visible paths with spaces while skipping local artifacts.
    """
    root = data.tempdir()
    _git(root, "init", "-q")
    (root / ".gitignore").write_text("ignored.txt\n", encoding="utf-8")
    (root / "ignored.txt").touch()
    (root / "new file.txt").touch()
    (root / "dir").mkdir()
    (root / "dir" / "tracked.txt").touch()
    _git(root, "add", "dir")
    (root / ".engtest").mkdir()
    (root / ".engtest" / "baseline.json").touch()
    (root / "__pycache__").mkdir()
    (root / "__pycache__" / "example.cpython-311.pyc").touch()

    snapshot = read_git_snapshot(root)

    assert set(snapshot) == {".gitignore", "dir/tracked.txt", "new file.txt"}
    assert snapshot["new file.txt"]["index"] is None


def test_snapshot_requires_the_git_working_tree_root() -> None:
    """
    A nested run cannot assume the rest of the repository is out of scope.
    """
    root = data.tempdir()
    _git(root, "init", "-q")
    nested = root / "nested"
    nested.mkdir()

    try:
        read_git_snapshot(nested)
    except SnapshotError as exc:
        message = str(exc)
    else:
        raise AssertionError("accepted a nested selection root")

    assert "Git working tree root" in message


def test_snapshot_reads_only_matching_bytes() -> None:
    """
    Match an empty file and reject changes, deletion, and a missing digest.
    """
    root = data.tempdir()
    _git(root, "init", "-q")
    path = root / "empty.py"
    path.touch()
    digest = read_git_snapshot(root)["empty.py"]["digest"]
    assert digest is not None

    matching = read_snapshot_bytes(path, digest)
    no_digest = read_snapshot_bytes(path, None)
    path.write_bytes(b"# changed")
    changed = read_snapshot_bytes(path, digest)
    path.unlink()
    missing = read_snapshot_bytes(path, digest)

    assert matching == b""
    assert no_digest is None
    assert changed is None
    assert missing is None


def _git(root: pathlib.Path, *args: str) -> None:
    """
    Run a checked Git command inside the snapshot fixture.
    """
    subprocess.run(["git", *args], cwd=root, check=True, capture_output=True)
