"""
Test the structure and formatting of Python source with ordinary assertions.
"""

import inspect
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from typing import Protocol, TypeGuard, cast, get_type_hints, overload

from libcst.metadata import CodePosition

from engtest.failures import AssertionDetails, describe_assertion
from engtest.lint._source import (
    Block,
    Function,
    IfHeader,
    SourceObject,
    _Docstring,
    _Expression,
    _Module,
    source_objects,
)

__all__ = ["Block", "Function", "IfHeader", "Violation", "check", "rule"]


class Rule(Protocol):
    __name__: str

    def __call__(self, function: Function, /) -> None:
        """
        Check one source function and signal any violation with an assertion.
        """
        ...


class _IfHeaderRule(Protocol):
    __name__: str

    def __call__(self, header: IfHeader, /) -> None:
        """
        Check one if or elif header and signal any violation with an assertion.
        """
        ...


class _ModuleRule(Protocol):
    __name__: str

    def __call__(self, module: _Module, /) -> None:
        """
        Check the structure of one module.
        """
        ...


class _DocstringRule(Protocol):
    __name__: str

    def __call__(self, docstring: _Docstring, /) -> None:
        """
        Check one docstring's source layout.
        """
        ...


class _ExpressionRule(Protocol):
    __name__: str

    def __call__(self, expression: _Expression, /) -> None:
        """
        Check an individual expression.
        """
        ...


LintRule = Rule | _IfHeaderRule | _ModuleRule | _DocstringRule | _ExpressionRule


@dataclass(frozen=True, slots=True)
class Violation:
    rule_name: str
    path: str
    line: int
    column: int
    function: str
    assertion: AssertionDetails | None
    message: str


@overload
def rule(function: Rule) -> Rule:
    """
    Declare a lint rule that checks a function definition.
    """


@overload
def rule(function: _IfHeaderRule) -> _IfHeaderRule:
    """
    Declare a lint rule that checks an if or elif header.
    """


@overload
def rule(function: _ModuleRule) -> _ModuleRule:
    """
    Declare an internal rule for a whole module.
    """


@overload
def rule(function: _DocstringRule) -> _DocstringRule:
    """
    Declare an internal rule for individual docstrings.
    """


@overload
def rule(function: _ExpressionRule) -> _ExpressionRule:
    """
    Declare an internal rule for individual expressions.
    """


def rule(function: LintRule) -> LintRule:
    """
    Declare a synchronous lint rule with one source-object parameter.
    """
    parameters = tuple(inspect.signature(function).parameters.values())
    positional = (inspect.Parameter.POSITIONAL_ONLY, inspect.Parameter.POSITIONAL_OR_KEYWORD)
    valid_signature = (
        len(parameters) == 1
        and parameters[0].kind in positional
        and not inspect.iscoroutinefunction(function)
        and not inspect.isgeneratorfunction(function)
        and not inspect.isasyncgenfunction(function)
    )
    if not valid_signature:
        raise TypeError("a lint rule must be a synchronous function with one positional parameter")
    annotation = get_type_hints(function).get(parameters[0].name)
    if not _supported_source(annotation):
        raise TypeError("the lint rule parameter must be annotated with Function or IfHeader")
    vars(function)["__engtest_lint_source__"] = annotation
    return function


def check(lint_rule: LintRule, source: str, *, path: str = "<string>") -> list[Violation]:
    """
    Apply a rule to each matching source object and return its violations.
    """
    return _check_rules((lint_rule,), source, path)


def _check_rules(rules: Iterable[LintRule], source: str, path: str, errors: list[str] | None = None) -> list[Violation]:
    """
    Apply the declared rules and retain paths and positions for all findings.
    """
    if not __debug__:
        raise RuntimeError("Python optimization disables assert statements")
    selected: dict[type[SourceObject], list[LintRule]] = {}
    for lint_rule in rules:
        source_type = _rule_source(lint_rule)
        if source_type is None:
            raise TypeError("lint rules must be declared with @rule")
        selected.setdefault(source_type, []).append(lint_rule)

    violations = []
    for subject, position in source_objects(source, path):
        for lint_rule in selected.get(type(subject), ()):
            violation = _apply_rule(lint_rule, subject, path, position, errors)
            if violation is not None:
                violations.append(violation)
    return violations


def _apply_rule(
    lint_rule: LintRule, subject: SourceObject, path: str, position: CodePosition, errors: list[str] | None
) -> Violation | None:
    """
    Turn assertions into violations and let CLI callers collect unexpected rule errors.
    """
    name = subject.name if isinstance(subject, (Function, _Docstring)) else ""
    try:
        # Each selected rule is registered for this subject type.
        cast(Callable[[SourceObject], None], lint_rule)(subject)
    except AssertionError as exc:
        return Violation(
            rule_name=lint_rule.__name__,
            path=path,
            line=position.line,
            column=position.column + 1,
            function=name,
            assertion=describe_assertion(exc),
            message=str(exc),
        )
    except (Exception, SystemExit) as exc:
        if errors is None:
            raise
        location = f"{path}:{position.line}:{position.column + 1}"
        label = f" ({name})" if name else ""
        errors.append(f"{location}: {lint_rule.__name__}{label}: {type(exc).__name__}: {exc}")
    return None


def _is_rule(value: object) -> bool:
    """
    Check whether a value carries a supported rule marker.
    """
    return _rule_source(value) is not None


def _rule_source(value: object) -> type[SourceObject] | None:
    """
    Identify the source object accepted by a decorated rule.
    """
    source_type = getattr(value, "__engtest_lint_source__", None)
    if _supported_source(source_type):
        return source_type
    return None


def _supported_source(value: object) -> TypeGuard[type[SourceObject]]:
    """
    Match only the source classes provided by the lint engine.
    """
    return any(value is kind for kind in (Function, IfHeader, _Module, _Docstring, _Expression))
