"""
Load test files with Python's package and standalone import mechanisms.
"""

import collections.abc
import contextlib
import hashlib
import importlib.util
import os
import pathlib
import sys
import tempfile
import types


@contextlib.contextmanager
def prepend_import_path(
    path: pathlib.Path,
) -> collections.abc.Generator[None, None, None]:
    """
    Put a directory first on the Python import path for the duration of a
    context, then restore the original path even if the context raises.
    """
    original_path = sys.path.copy()
    sys.path.insert(0, str(path))
    try:
        yield
    finally:
        sys.path[:] = original_path


@contextlib.contextmanager
def fresh_import_cache() -> collections.abc.Generator[None]:
    """
    Isolate imports from timestamp bytecode left by earlier runs.
    """
    original = sys.pycache_prefix
    with tempfile.TemporaryDirectory() as directory:
        sys.pycache_prefix = directory
        try:
            yield
        finally:
            sys.pycache_prefix = original


def load_test_module(path: pathlib.Path) -> types.ModuleType:
    """
    Import a test file and return its module.

    Import package members by their qualified name and verify the file that
    Python resolved. Load other files directly from their path.
    """
    import_root = path.parent
    while import_root.name.isidentifier() and (import_root / "__init__.py").is_file():
        import_root = import_root.parent

    if import_root == path.parent or not path.stem.isidentifier():
        return _load_standalone_module(path)

    module_name = ".".join(path.relative_to(import_root).with_suffix("").parts)
    with prepend_import_path(import_root):
        module = importlib.import_module(module_name)

    origin = getattr(module, "__file__", None)
    if origin is None or pathlib.Path(origin).resolve() != path.resolve():
        raise ImportError(f"{module.__name__} resolved to {origin}, expected {path}")
    return module


def _load_standalone_module(path: pathlib.Path) -> types.ModuleType:
    """
    Give standalone test files path-derived module names so files with the
    same basename can coexist. Remove the module entry if the import fails.
    """
    digest = hashlib.sha256(os.fsencode(path)).hexdigest()
    name = f"_engtest_{digest}"
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise ImportError(f"Could not load {path}")

    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    try:
        spec.loader.exec_module(module)
    except BaseException:
        sys.modules.pop(name, None)
        raise
    return module
