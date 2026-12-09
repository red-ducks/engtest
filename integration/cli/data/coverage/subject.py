from contextlib import contextmanager

VALUE = 42


class Local:
    def __repr__(self):
        return "from diagnostics"


@contextmanager
def resource():
    ready = VALUE
    try:
        yield ready
    finally:
        ready = None


def choose(first):
    if first:
        return "first"
    return "second"
