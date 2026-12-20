"""
Check the effective lint settings for a project.
"""

from pathlib import Path

from engtest import data, expect_error, param


def lint_config(options: str) -> Path:
    """
    Create a project configuration with the given lint options.
    """
    config = data.tempdir() / "pyproject.toml"
    config.write_text(f"[tool.engtest.lint]\n{options}\n", encoding="utf-8")
    return config


def test_configured_rules() -> None:
    """
    Apply both limits and ignore only the requested rule.
    """
    config = lint_config(
        'ignore = ["function_docstring"]\nfunction_length.max_lines = 4\nfunction_complexity.max_complexity = 1'
    )
    source = "def count(items):\n    for item in items:\n        if item:\n            print(item)\n    return 0\n"
    from engtest.lint import check
    from engtest.lint._settings import load_settings
    from engtest.lint.defaults import function_length

    rules = load_settings(config).rules([function_length])
    violations = [item for rule in rules for item in check(rule, source)]

    assert [(item.rule_name, item.message) for item in violations] == [
        ("function_length", "Function has 5 lines, limit is 4"),
        ("function_complexity", "Cognitive complexity is 3, limit is 1"),
    ]


@param("defaults = 1", "defaults", TypeError)
@param('ignore = "function_length"', "ignore", TypeError)
@param('ignore = ["typo"]', "typo")
@param("function_length = false", "function_length", TypeError)
@param("function_length.limit = 20", "function_length.limit")
@param("function_length.max_lines = true", "function_length.max_lines")
@param("function_length.max_lines = 0", "function_length.max_lines")
@param("function_complexity.max_complexity = -1", "function_complexity.max_complexity")
@param("defaults = false\nfunction_complexity.max_complexity = 1.5", "function_complexity.max_complexity")
def test_invalid_lint_options(options: str, name: str, error_type: type[Exception] = ValueError) -> None:
    """
    Identify unknown settings and invalid values even with defaults off.
    """
    config = lint_config(options)
    from engtest.lint._settings import load_settings

    error = expect_error(error_type, load_settings, config)

    assert name in str(error)
