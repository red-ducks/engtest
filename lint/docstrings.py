"""
Enforce documentation on Engtest's in-scope function definitions.
"""

from engtest.lint import Function, rule


@rule
def function_docstring(function: Function) -> None:
    """
    Require a nonblank docstring at the start of the definition.
    """
    docstring = function.docstring or ""
    assert docstring.strip(), "Function must have a nonblank docstring"
