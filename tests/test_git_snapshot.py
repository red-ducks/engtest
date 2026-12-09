import pathlib
import subprocess
import tempfile

from engtest.git_snapshot import SnapshotError, read_git_snapshot


def test_snapshot_distinguishes_staged_bytes_from_working_bytes() -> None:
    """
    A staged edit remains visible after reverting the working file.
    """
    with tempfile.TemporaryDirectory() as directory:
        root = pathlib.Path(directory)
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
        assert current["digest"] == (
            "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad"
        )


def test_snapshot_identifies_both_paths_of_a_rename_and_a_deletion() -> None:
    """
    Renamed and deleted paths remain distinguishable across Git states.
    """
    with tempfile.TemporaryDirectory() as directory:
        root = pathlib.Path(directory)
        _git(root, "init", "-q")
        (root / "original.txt").write_text("original", encoding="utf-8")
        (root / "deleted.txt").write_text("deleted", encoding="utf-8")
        _git(root, "add", ".")
        before = read_git_snapshot(root)

        _git(root, "mv", "original.txt", "renamed.txt")
        (root / "deleted.txt").unlink()
        snapshot = read_git_snapshot(root)

        assert set(snapshot) == {"renamed.txt", "deleted.txt"}
        assert snapshot["renamed.txt"]["digest"] == before["original.txt"]["digest"]
        assert snapshot["deleted.txt"]["digest"] is None
        assert snapshot["deleted.txt"]["index"] == before["deleted.txt"]["index"]

        _git(root, "add", "-u")
        assert set(read_git_snapshot(root)) == {"renamed.txt"}


def test_snapshot_respects_git_ignore_and_omits_generated_cache_files() -> None:
    """
    Capture Git-visible paths with spaces while skipping local artifacts.
    """
    with tempfile.TemporaryDirectory() as directory:
        root = pathlib.Path(directory)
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
    with tempfile.TemporaryDirectory() as directory:
        root = pathlib.Path(directory)
        _git(root, "init", "-q")
        nested = root / "nested"
        nested.mkdir()
        try:
            read_git_snapshot(nested)
        except SnapshotError as exc:
            assert "Git working tree root" in str(exc)
        else:
            raise AssertionError("accepted a nested selection root")


def _git(root: pathlib.Path, *args: str) -> None:
    subprocess.run(["git", *args], cwd=root, check=True, capture_output=True)
