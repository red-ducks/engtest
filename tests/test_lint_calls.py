"""
Check positional arguments through the public lint interface.
"""

from tests.lint_support import lint_tools

# --- Tests ---


def test_local_signatures() -> None:
    """
    Exempt only calls that resolve to positional-only or variadic definitions.
    """
    lint = lint_tools()

    source = """def send(a, b, c, d, e, f, /): pass
def outer():
    def emit(*values): pass
    emit(a, b, c, d, e, f)
    send(a, b, c, d, e, f)
def other(send):
    send(a, b, c, d, e, f)
    emit(a, b, c, d, e, f)
def named(a, b, c, d, e, f, **kwargs): pass
named(a, b, c, d, e, f)
"""
    violations = lint.check(lint.defaults.positional_argument_count, source)

    assert [item.line for item in violations] == [7, 8, 10]


def test_local_methods() -> None:
    """
    Recognize constructors and methods without matching unrelated attributes.
    """
    lint = lint_tools()

    source = """class Log:
    def __init__(self, *args): self.emit(*args)
    def emit(self, *args): pass
    def example(self):
        self.emit(a, b, c, d, e, f)
Log(a, b, c, d, e, f)
Log.emit(log, a, b, c, d, e, f)
other.emit(a, b, c, d, e, f)
class Other:
    def emit(self, *args): pass
    def emit(self, a, b, c, d, e): pass
Other.emit(log, a, b, c, d, e)
"""
    violations = lint.check(lint.defaults.positional_argument_count, source)

    assert [item.line for item in violations] == [8, 12]


def test_constructor_with_only_new() -> None:
    """
    Use the allocation signature when the class has no initializer.
    """
    lint = lint_tools()

    source = """class Record:
    def __new__(cls, *values): pass
Record(a, b, c, d, e, f)
"""

    assert lint.check(lint.defaults.positional_argument_count, source) == []


def test_direct_lambda() -> None:
    """
    Recognize a variadic lambda at the call site.
    """
    lint = lint_tools()

    assert lint.check(lint.defaults.positional_argument_count, "(lambda *args: None)(1,2,3,4,5,6)") == []


# --- Failures ---


def test_reassigned_method() -> None:
    """
    Ignore a variadic signature once the class replaces that method.
    """
    lint = lint_tools()

    source = """class Log:
    def emit(self, *values): pass
    emit = other
Log.emit(a, b, c, d, e, f)
"""
    violations = lint.check(lint.defaults.positional_argument_count, source)

    assert [item.line for item in violations] == [4]


def test_long_calls() -> None:
    """
    Count explicit positional values at module level and inside nested calls.
    """
    lint = lint_tools()

    source = """send(a, b, c, d, e, *args, mode=m, **kwargs)
send(a, b, c, *args, d, e, f, mode=m)
def outer():
    return wrap(send(a, b, c, d, e, f))
"""
    violations = lint.check(lint.defaults.positional_argument_count, source)

    assert [(item.line, item.column) for item in violations] == [(2, 1), (4, 17)]
    assert violations[0].message == "Call has 6 positional arguments, limit is 5"
    assert lint.check(lint.defaults.positional_argument_count, source, path="nested/test_rows.py") == []
