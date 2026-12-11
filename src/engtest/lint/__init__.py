"""
Test the structure and formatting of Python source with ordinary assertions.
"""

import inspect
from collections.abc import Iterable
from dataclasses import dataclass
from typing import Protocol, get_type_hints

from engtest.failures import AssertionDetails, describe_assertion
from engtest.lint._source import Block, Function, functions

__all__ = ["Block", "Function", "Violation", "check", "rule"]


class Rule(Protocol):
    __name__: str

    def __call__(self, function: Function, /) -> None:
        """
        Check one source function and signal any violation with an assertion.
        """
        ...


@dataclass(frozen=True, slots=True)
class Violation:
    rule_name: str
    path: str
    line: int
    column: int
    function: str
    assertion: AssertionDetails | None
    message: str


def rule(function: Rule) -> Rule:
    """
    Declare a synchronous lint rule with one source-object parameter.
    """
    parameters = tuple(inspect.signature(function).parameters.values())
    if (
        len(parameters) != 1
        or parameters[0].kind
        not in {
            inspect.Parameter.POSITIONAL_ONLY,
            inspect.Parameter.POSITIONAL_OR_KEYWORD,
        }
        or inspect.iscoroutinefunction(function)
        or inspect.isgeneratorfunction(function)
        or inspect.isasyncgenfunction(function)
    ):
        raise TypeError(
            "a lint rule must be a synchronous function with one positional parameter"
        )
    annotation = get_type_hints(function).get(parameters[0].name)
    if annotation is not Function:
        raise TypeError("the lint rule parameter must be annotated with Function")
    vars(function)["__engtest_lint_source__"] = annotation
    return function


def check(lint_rule: Rule, source: str, *, path: str = "<string>") -> list[Violation]:
    """
    Apply a rule to each matching source object and return its violations.
    """
    return _check_rules((lint_rule,), source, path)


def _check_rules(
    rules: Iterable[Rule], source: str, path: str, errors: list[str] | None = None
) -> list[Violation]:
    """
    Apply the declared rules and retain paths and positions for all findings.
    """
    if not __debug__:
        raise RuntimeError("Python optimization disables assert statements")
    selected = tuple(rules)
    for lint_rule in selected:
        if not _is_rule(lint_rule):
            raise TypeError("lint rules must be declared with @rule")

    violations = []
    for function, position in functions(source, path):
        for lint_rule in selected:
            try:
                lint_rule(function)
            except AssertionError as exc:
                violations.append(
                    Violation(
                        lint_rule.__name__,
                        path,
                        position.line,
                        position.column + 1,
                        function.name,
                        describe_assertion(exc),
                        str(exc),
                    )
                )
            except (Exception, SystemExit) as exc:
                if errors is None:
                    raise
                location = f"{path}:{position.line}:{position.column + 1}"
                errors.append(
                    f"{location}: {lint_rule.__name__} ({function.name}): "
                    f"{type(exc).__name__}: {exc}"
                )
    return violations


def _is_rule(value: object) -> bool:
    """
    Check whether a value carries the rule decorator's Function marker.
    """
    return getattr(value, "__engtest_lint_source__", None) is Function
