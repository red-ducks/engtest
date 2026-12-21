"""
Read lint settings and select bundled rules independently of project rules.
"""

from dataclasses import dataclass
from pathlib import Path

from engtest.configuration import read_engtest_settings
from engtest.lint import LintRule, defaults

_DEFAULTS: tuple[LintRule, ...] = (
    defaults.function_length,
    defaults.test_body_length,
    defaults.function_complexity,
    defaults.function_docstring,
    defaults.multiline_docstring,
    defaults.single_line_if_header,
    defaults.no_nested_conditional_expressions,
    defaults.comprehension_complexity,
    defaults.condition_complexity,
    defaults.arrange_act_assert,
    defaults.no_try_or_else_in_tests,
    defaults.no_if_in_tests,
    defaults.no_loops_in_tests,
    defaults.no_compound_assertions,
    defaults.no_conditional_assertions,
    defaults.test_file_sections,
)


@dataclass(frozen=True)
class LintSettings:
    defaults: list[LintRule]
    overrides: dict[LintRule, LintRule]
    references: list[str] | None
    paths: list[str]
    excludes: list[str]

    def rules(self, project: list[LintRule]) -> list[LintRule]:
        """
        Apply limits once per default and preserve project selection order.
        """
        selected = self.defaults + [rule for rule in project if rule not in self.defaults]
        return [self.overrides.get(rule, rule) for rule in selected]


def load_settings(config: Path) -> LintSettings:
    """
    Validate project lint options before importing any project code.
    """
    settings = read_engtest_settings(config).get("lint", {})
    if not isinstance(settings, dict):
        raise TypeError("tool.engtest.lint must be a TOML table")
    allowed = {
        "rules",
        "paths",
        "exclude",
        "defaults",
        "ignore",
        "function_length",
        "test_body_length",
        "function_complexity",
        "comprehension_complexity",
        "condition_complexity",
    }
    if unknown := settings.keys() - allowed:
        raise ValueError(f"unknown setting tool.engtest.lint.{min(unknown)}")
    references = _strings("rules", settings["rules"]) if "rules" in settings else None
    if references == []:
        raise ValueError("configure at least one rule in tool.engtest.lint.rules")
    paths = _strings("paths", settings.get("paths", ["."]))
    excludes = _strings("exclude", settings.get("exclude", []))
    use_defaults = settings.get("defaults", True)
    if not isinstance(use_defaults, bool):
        raise TypeError("tool.engtest.lint.defaults must be a TOML boolean")
    ignored = set(_strings("ignore", settings.get("ignore", [])))
    if unknown := ignored - {rule.__name__ for rule in _DEFAULTS}:
        raise ValueError(f"unknown rule in tool.engtest.lint.ignore: {min(unknown)}")
    enabled = [rule for rule in _DEFAULTS if rule.__name__ not in ignored] if use_defaults else []
    return LintSettings(enabled, _overrides(settings), references, paths, excludes)


def _overrides(settings: dict[str, object]) -> dict[LintRule, LintRule]:
    """
    Validate configured limits even when their rules are disabled.
    """
    lines = _limit(settings, "function_length", "max_lines")
    body_lines = _limit(settings, "test_body_length", "max_lines")
    score = _limit(settings, "function_complexity", "max_complexity")
    clauses = _limit(settings, "comprehension_complexity", "max_for_clauses")
    operands = _limit(settings, "condition_complexity", "max_operands")
    overrides: dict[LintRule, LintRule] = {}
    if lines is not None:
        overrides[defaults.function_length] = defaults._length_rule(lines)
    if body_lines is not None:
        overrides[defaults.test_body_length] = defaults._test_body_length_rule(body_lines)
    if score is not None:
        overrides[defaults.function_complexity] = defaults._complexity_rule(score)
    if clauses is not None:
        overrides[defaults.comprehension_complexity] = defaults._comprehension_rule(clauses)
    if operands is not None:
        overrides[defaults.condition_complexity] = defaults._condition_rule(operands)
    return overrides


def _limit(settings: dict[str, object], name: str, key: str) -> int | None:
    """
    Read the optional positive integer limit for a bundled rule.
    """
    table = settings.get(name, {})
    setting = f"tool.engtest.lint.{name}"
    if not isinstance(table, dict):
        raise TypeError(f"{setting} must be a TOML table")
    if unknown := table.keys() - {key}:
        raise ValueError(f"unknown setting {setting}.{min(unknown)}")
    if key not in table:
        return None
    value = table[key]
    if type(value) is not int or value < 1:
        raise ValueError(f"{setting}.{key} must be a positive integer")
    return value


def _strings(name: str, value: object) -> list[str]:
    """
    Require a list of strings for the named lint setting.
    """
    if isinstance(value, list) and all(isinstance(item, str) and item for item in value):
        return value
    raise TypeError(f"tool.engtest.lint.{name} must be an array of non-empty strings")
