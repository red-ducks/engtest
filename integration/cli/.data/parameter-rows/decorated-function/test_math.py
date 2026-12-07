import os
from unittest.mock import patch

from engtest import param

@param()
@patch("os.getcwd")
def test_cwd(mock_getcwd):
    assert os.getcwd is mock_getcwd
