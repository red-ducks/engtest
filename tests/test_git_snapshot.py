import os
import pathlib
import subprocess

from engtest import data, expect_error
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


def test_snapshot_distinguishes_untracked_names_from_index_entries() -> None:
    """
    An index-like name stays untracked alongside an ignored but tracked file.
    """
    root = data.tempdir()
    _git(root, "init", "-q")
    (root / ".gitignore").write_text("*.txt\n", encoding="utf-8")
    (root / "tracked.txt").touch()
    _git(root, "add", "-f", "tracked.txt")
    name = "H 100644 abc 0 new file" if os.name == "nt" else "H 100644 abc 0\tnew\nfile"
    (root / name).touch()

    snapshot = read_git_snapshot(root)

    assert snapshot[name]["index"] is None
    assert snapshot["tracked.txt"]["index"] is not None


def test_snapshot_rejects_a_link_in_a_tracked_parent() -> None:
    """
    An ignored link replacing a directory cannot redirect a tracked file.
    """
    if os.name != "posix":
        return
    root = data.tempdir()
    _git(root, "init", "-q")
    folder = root / "folder"
    folder.mkdir()
    (folder / "tracked").touch()
    _git(root, "add", "folder")
    (root / ".gitignore").write_text("folder\n", encoding="utf-8")
    target = folder.rename(root / "target")
    folder.symlink_to(target, target_is_directory=True)

    error = expect_error(SnapshotError, read_git_snapshot, root)

    assert "folder/tracked" in str(error)


def test_snapshot_rehashes_same_size_edits_with_restored_timestamps() -> None:
    """
    Working bytes remain authoritative even when metadata matches a prior read.
    """
    root = data.tempdir()
    _git(root, "init", "-q")
    path = root / "input.txt"
    path.write_bytes(b"abc")
    times = path.stat()
    before = read_git_snapshot(root)["input.txt"]

    path.write_bytes(b"def")
    os.utime(path, ns=(times.st_atime_ns, times.st_mtime_ns))
    after = read_git_snapshot(root)["input.txt"]

    assert after["digest"] != before["digest"]


def test_snapshot_rejects_untracked_nested_repositories() -> None:
    """
    Git omits the contents of an untracked repository under the project.
    """
    root = data.tempdir()
    _git(root, "init", "-q")
    _git(root, "init", "-q", "nested")

    error = expect_error(SnapshotError, read_git_snapshot, root)

    assert "nested Git repository" in str(error)


def test_snapshot_tracks_working_executable_changes_separately() -> None:
    """
    A change in the owner's execute bit affects the working state alone.
    """
    if os.name != "posix":
        return
    root = data.tempdir()
    _git(root, "init", "-q")
    path = root / "script"
    path.touch(mode=0o644)
    _git(root, "add", "script")
    before = read_git_snapshot(root)["script"]

    path.chmod(0o755)
    after = read_git_snapshot(root)["script"]

    assert not before["executable"]
    assert after == {**before, "executable": True}


def test_snapshot_requires_the_git_working_tree_root() -> None:
    """
    A nested run cannot assume the rest of the repository is out of scope.
    """
    root = data.tempdir()
    _git(root, "init", "-q")
    nested = root / "nested"
    nested.mkdir()

    error = expect_error(SnapshotError, read_git_snapshot, nested)

    assert "Git working tree root" in str(error)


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
