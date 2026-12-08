class Meta(type):
    def __eq__(self, other):
        raise RuntimeError("metaclass equality")


class Scalar(metaclass=Meta):
    def __repr__(self):
        return "Scalar()"


def test_scalar():
    actual, expected = Scalar(), Scalar()
    assert actual == expected, "original assertion"
