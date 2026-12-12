"""
Check completion for the default test run alongside subcommands.
"""

import os
from unittest.mock import patch

from engtest import param


@param("BASH_VERSION", "complete -o default -F _engtest engtest")
@param("ZSH_VERSION", "commands || _files")
def test_target_path_fallback(shell_marker: str, fallback: str) -> None:
    """
    The detected shell can complete file paths when no command matches.
    """
    from engtest._commands import app

    with patch.dict(os.environ, {shell_marker: "1"}, clear=True):
        script = app.generate_completion()

    assert fallback in script
