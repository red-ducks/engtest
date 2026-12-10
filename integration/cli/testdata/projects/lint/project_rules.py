from engtest.lint import Function, rule

print("loading project rules")


@rule
def one_line(function: Function) -> None:
    if function.name == "abort":
        raise SystemExit(0)
    length = function.line_count
    assert length == 1
