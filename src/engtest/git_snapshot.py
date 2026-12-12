"""
Capture the Git index and the working files visible to Git.
"""

import hashlib
import os
import pathlib
import stat
import subprocess
from typing import TypedDict


class SnapshotError(Exception):
    """
    Explain why the checkout cannot supply a trustworthy snapshot.
    """


class FileState(TypedDict):
    """
    Record the current file separately from its staged Git entry.
    """

    digest: str | None
    index: str | None
    executable: bool


GitSnapshot = dict[str, FileState]


def read_snapshot_bytes(path: pathlib.Path, digest: str | None) -> bytes | None:
    """
    Read the file only if its bytes can be verified against the snapshot digest.
    """
    if digest is None:
        return None
    try:
        source = path.read_bytes()
    except OSError:
        return None
    return source if hashlib.sha256(source).hexdigest() == digest else None


def read_git_snapshot(root: pathlib.Path) -> GitSnapshot:
    """
    Snapshot a Git worktree root, including unstaged and staged deletions.

    An index-only file has no worktree digest. A path removed from both the
    index and the working tree is absent. A rename changes the paths on both
    sides without relying on Git rename heuristics.
    """
    top_level = _git(root, "rev-parse", "--show-toplevel").removesuffix(b"\n")
    root = root.resolve()
    if pathlib.Path(os.fsdecode(top_level)).resolve() != root:
        raise SnapshotError("start engtest at the Git working tree root")

    paths = _git_paths(root)
    return {name: _file_state(root, name, paths[name]) for name in sorted(paths)}


def _git_paths(root: pathlib.Path) -> dict[str, str | None]:
    """
    Tag records so even untracked names containing tabs cannot mimic index entries.
    """
    result: dict[str, str | None] = {}
    entries = _git(root, "ls-files", "--stage", "--others", "--exclude-standard", "-t", "-z")
    for record in filter(None, entries.split(b"\0")):
        tag, entry = record.split(b" ", 1)
        if tag == b"?":
            name = os.fsdecode(entry)
            if _include_untracked(name):
                result[name] = None
            continue

        metadata, path = entry.split(b"\t", 1)
        name = os.fsdecode(path)
        mode, object_id, stage = metadata.split()
        if stage != b"0":
            raise SnapshotError(f"unmerged Git index entry for {name!r}")
        if mode not in {b"100644", b"100755"}:
            raise SnapshotError(f"unsupported Git index entry for {name!r}")
        result[name] = f"{mode.decode('ascii')} {object_id.decode('ascii')}"
    return result


def _include_untracked(name: str) -> bool:
    """
    Ignore generated files and refuse repositories whose contents Git omits.
    """
    parts = name.split("/")
    if parts[0] == ".engtest" or "__pycache__" in parts or name.endswith(".pyc"):
        return False
    if name.endswith("/"):
        raise SnapshotError(f"unsupported nested Git repository at {name!r}")
    return True


def _inspect_working_file(root: pathlib.Path, name: str) -> tuple[str, int]:
    """
    Check links below the resolved root without resolving its ancestors per file.
    """
    if os.name != "posix":
        # Retain native resolution for junctions and other Windows reparse points.
        path = root / name
        if path.resolve() != path:
            raise SnapshotError(f"unsupported symbolic link at {name!r}")
        return os.fspath(path), path.lstat().st_mode

    current = os.fspath(root)
    for part in name.split("/"):
        if part in {"", ".", ".."}:
            raise SnapshotError(f"invalid Git working path {name!r}")
        current = os.path.join(current, part)
        mode = os.lstat(current).st_mode
        if stat.S_ISLNK(mode):
            raise SnapshotError(f"unsupported symbolic link at {name!r}")
    return current, mode


def _file_state(root: pathlib.Path, name: str, index: str | None) -> FileState:
    """
    Combine the staged identity with the current file digest or deletion state.
    """
    try:
        path, mode = _inspect_working_file(root, name)
    except (FileNotFoundError, NotADirectoryError):
        return FileState(digest=None, index=index, executable=False)
    except (OSError, RuntimeError) as exc:
        raise SnapshotError(f"could not inspect {name!r} in the Git working tree") from exc

    if stat.S_ISDIR(mode) and index is not None:
        # A directory can occupy a path that used to be a tracked file.
        return FileState(digest=None, index=index, executable=False)
    if not stat.S_ISREG(mode):
        raise SnapshotError(f"unsupported Git working file at {name!r}")
    try:
        with open(path, "rb") as file:
            digest = hashlib.file_digest(file, "sha256").hexdigest()
    except OSError as exc:
        raise SnapshotError(f"could not read {name!r} in the Git working tree") from exc
    return FileState(digest=digest, index=index, executable=bool(mode & stat.S_IXUSR))


def _git(root: pathlib.Path, *args: str) -> bytes:
    """
    Run a bounded Git query and surface failures as snapshot errors.
    """
    try:
        result = subprocess.run(
            ["git", *args],
            cwd=root,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            check=True,
            timeout=10,
        )
    except FileNotFoundError as exc:
        raise SnapshotError("Git is unavailable") from exc
    except (OSError, subprocess.SubprocessError) as exc:
        raise SnapshotError(f"Git could not read the working tree ({args[0]})") from exc
    return result.stdout
