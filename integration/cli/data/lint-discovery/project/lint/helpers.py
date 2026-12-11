from engtest.lint import Function, rule


@rule
def from_elsewhere(function: Function) -> None:
    assert function.name == "allowed"
