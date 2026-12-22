"""
Recognize edits confined to functions that did not run during Discovery.
"""

import ast
import hashlib
from collections import Counter
from typing import TypedDict, TypeGuard


class DiscoverySignature(TypedDict):
    digest: str
    cold_functions: list[str]
    observed_tests: list[str] | None


def discovery_signature(source: bytes, lines: set[int] | None, *, test_file: bool) -> DiscoverySignature:
    """
    Preserve module code, signatures, decorators, and bodies used in Discovery.
    """
    module = ast.parse(source)
    functions = _top_level_functions(module)
    # For a lazy import, case-level coverage cannot distinguish initialization
    # from later calls. Allow body-only edits in declaration-only modules.
    bodies_may_change = lines is not None or all(
        isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and _inert_declaration(node)
        for node in _module_statements(module)
    )
    cold = [
        node.name
        for node in _unique_undecorated_functions(functions)
        if bodies_may_change and not _body_observed(node, lines)
    ]
    cold_names = set(cold)
    observed_tests = [node.name for node in functions if node.name not in cold_names] if test_file else None
    return {
        "digest": _digest(module, cold_names, observed_tests),
        "cold_functions": cold,
        "observed_tests": observed_tests,
    }


def _body_observed(node: ast.FunctionDef | ast.AsyncFunctionDef, lines: set[int] | None) -> bool:
    """
    Check for Discovery activity within a function body.
    """
    return any(
        statement.lineno <= line <= (statement.end_lineno or statement.lineno)
        for statement in node.body
        for line in lines or ()
    )


def matches_discovery(source: bytes, signature: DiscoverySignature) -> bool:
    """
    Check current source against the saved module code and Discovery bodies.
    """
    try:
        module = ast.parse(source)
        current = _digest(module, set(signature["cold_functions"]), signature["observed_tests"])
    except (SyntaxError, ValueError, RecursionError):
        return False
    return current == signature["digest"]


def is_standalone_test_file(source: bytes) -> bool:
    """
    Check whether importing a new Test File only binds plain test functions.
    """
    try:
        module = ast.parse(source)
    except (SyntaxError, ValueError, RecursionError):
        return False
    statements = _module_statements(module)
    return bool(statements) and all(_plain_test(node) for node in statements)


def _digest(module: ast.Module, cold: set[str], observed_tests: list[str] | None) -> str:
    """
    Hash the module's Discovery-visible code after masking verified cold bodies.
    """
    if observed_tests is not None:
        known = cold.union(observed_tests)
        module.body = [node for node in module.body if not (_plain_test(node) and node.name not in known)]
    _mask_cold_bodies(module, cold)
    return hashlib.sha256(ast.dump(module).encode()).hexdigest()


def _mask_cold_bodies(module: ast.Module, cold: set[str]) -> None:
    """
    Remove cold function bodies while preserving their docstrings.
    """
    for node in _unique_undecorated_functions(_top_level_functions(module)):
        if node.name in cold:
            doc = ast.get_docstring(node, clean=False)
            node.body = ([] if doc is None else [ast.Expr(ast.Constant(doc))]) + [ast.Pass()]


def _top_level_functions(
    module: ast.Module,
) -> list[ast.FunctionDef | ast.AsyncFunctionDef]:
    """
    Collect functions defined directly in the module.
    """
    return [node for node in module.body if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))]


def _unique_undecorated_functions(
    functions: list[ast.FunctionDef | ast.AsyncFunctionDef],
) -> list[ast.FunctionDef | ast.AsyncFunctionDef]:
    """
    Keep undecorated functions whose names occur only once.
    """
    counts = Counter(node.name for node in functions)
    return [node for node in functions if counts[node.name] == 1 and not node.decorator_list]


def _plain_test(node: ast.stmt) -> TypeGuard[ast.FunctionDef]:
    """
    Recognize a standalone Test Function that can be declared without inputs.
    """
    # A new standalone declaration needs no import-time evaluation.
    return (
        isinstance(node, ast.FunctionDef)
        and node.name.startswith("test_")
        and _inert_declaration(node)
        and not node.args.posonlyargs
        and not node.args.args
        and not node.args.kwonlyargs
        and node.args.vararg is None
        and node.args.kwarg is None
    )


def _inert_declaration(node: ast.FunctionDef | ast.AsyncFunctionDef) -> bool:
    """
    Check whether defining a function can occur without evaluating user code.
    """
    args = node.args
    return (
        not node.decorator_list
        and not getattr(node, "type_params", ())
        and not args.defaults
        and not any(args.kw_defaults)
        and all(
            arg is None or arg.annotation is None
            for arg in (
                *args.posonlyargs,
                *args.args,
                *args.kwonlyargs,
                args.vararg,
                args.kwarg,
            )
        )
        and (node.returns is None or isinstance(node.returns, ast.Constant))
    )


def _module_statements(module: ast.Module) -> list[ast.stmt]:
    """
    Return module statements after its optional leading docstring.
    """
    return module.body[1:] if ast.get_docstring(module) is not None else module.body
