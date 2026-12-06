"""
Check the screen a developer sees while the installed command runs.
"""

import io
import os
import pathlib
import select
import struct
import subprocess
import sys
import tempfile
import time
import traceback
import unittest
from unittest.mock import patch

import pyte

from engtest.events import RunStarted, TestResult
from engtest.reporting import TerminalReporter


@unittest.skipUnless(os.name == "posix", "requires a pseudo-terminal")
class TerminalIntegrationTests(unittest.TestCase):
    def test_live_rows_update_in_place_with_capture_enabled(self) -> None:
        """
        Look at the terminal before completion and after the final redraw.
        """
        for width, no_color in ((74, False), (24, True)):
            with self.subTest(width=width, no_color=no_color):
                self.check_live_run(width, no_color)

    def check_live_run(self, width: int, no_color: bool) -> None:
        import fcntl
        import pty
        import termios

        height = 65
        screen = pyte.Screen(width, height)
        terminal = pyte.ByteStream(screen)
        env = dict(os.environ, TERM="xterm-256color", PYTHONIOENCODING="utf-8")
        for key in ("COLUMNS", "LINES", "TTY_COMPATIBLE", "FORCE_COLOR", "NO_COLOR"):
            env.pop(key, None)
        if no_color:
            env["NO_COLOR"] = ""

        output, child = pty.openpty()
        self.addCleanup(os.close, output)
        try:
            fcntl.ioctl(
                child, termios.TIOCSWINSZ, struct.pack("HHHH", height, width, 0, 0)
            )
            with tempfile.TemporaryDirectory() as directory:
                root = pathlib.Path(directory)
                (root / "auth").mkdir()
                (root / "auth/test_user.py").write_text(
                    "def test_user():\n    print('quiet success')\n"
                )
                (root / "payments").mkdir()
                (root / "payments/test_charge.py").write_text(
                    "import pathlib, sys, time\n"
                    "def test_charge():\n"
                    "    print('printed before the failure')\n"
                    "    print('debug on stderr', file=sys.stderr)\n"
                    "    while not pathlib.Path('release').exists():\n"
                    "        time.sleep(0.01)\n"
                    "    assert 100 == 80\n"
                )
                executable = pathlib.Path(sys.executable).with_name("engtest")
                with subprocess.Popen(
                    [executable, "--seed", "0"],
                    cwd=root,
                    env=env,
                    stdout=child,
                    stderr=child,
                ) as process:
                    try:
                        deadline = time.monotonic() + 5
                        while time.monotonic() < deadline:
                            if select.select([output], [], [], 0.1)[0]:
                                terminal.feed(os.read(output, 65536))
                            if any("✓ auth" in line for line in screen.display):
                                break
                        self.assertIsNone(process.poll(), screen.display)
                        auth_row = next(
                            (
                                index
                                for index, line in enumerate(screen.display)
                                if "✓ auth" in line
                            ),
                            None,
                        )
                        self.assertIsNotNone(auth_row, screen.display)
                        self.assertTrue(
                            any("· payments" in line for line in screen.display),
                            screen.display,
                        )
                        self.assertTrue(any("0/1" in line for line in screen.display))
                        self.assertFalse(
                            any(
                                "printed before the failure" in line
                                for line in screen.display
                            )
                        )

                        (root / "release").touch()
                        deadline = time.monotonic() + 5
                        while time.monotonic() < deadline:
                            if select.select([output], [], [], 0.1)[0]:
                                terminal.feed(os.read(output, 65536))
                            elif process.poll() is not None:
                                break
                        self.assertEqual(process.wait(timeout=2), 1, screen.display)
                    finally:
                        if process.poll() is None:
                            process.kill()
        finally:
            os.close(child)

        contents = "\n".join(screen.display)
        self.assertEqual(contents.count("◆ TEST"), 1, contents)
        self.assertEqual(contents.count("✓ auth"), 1, contents)
        assert auth_row is not None
        self.assertIn("✓ auth", screen.display[auth_row])
        self.assertIn("× payments", contents)
        self.assertIn("1 failed · 1 passed", contents)
        self.assertIn("printed before the failure", " ".join(contents.split()))
        self.assertIn("debug on stderr", contents)
        self.assertNotIn("quiet success", contents)
        self.assertFalse(screen.cursor.hidden)
        payments_row = next(
            index for index, line in enumerate(screen.display) if "× payments" in line
        )
        self.assertEqual(
            screen.buffer[auth_row][0].fg, "default" if no_color else "green"
        )
        self.assertEqual(
            screen.buffer[payments_row][0].fg, "default" if no_color else "red"
        )

    def test_narrow_live_overview_keeps_the_run_progress_visible(self) -> None:
        """
        Mixed results across many directories leave room for the live footer.
        """

        class TerminalStream(io.StringIO):
            def isatty(self) -> bool:
                return True

        width, height = 24, 24
        screen = pyte.Screen(width, height)
        terminal = pyte.Stream(screen)
        output = TerminalStream()
        groups = [
            [f"suite_{group:02}/test_suite.py::test_{index}" for index in range(3)]
            for group in range(10)
        ]
        failure = traceback.TracebackException.from_exception(AssertionError())
        settings = {
            "TERM": "xterm-256color",
            "TTY_COMPATIBLE": "1",
            "COLUMNS": str(width),
            "LINES": str(height),
        }
        with (
            patch.dict(os.environ, settings),
            TerminalReporter(output, pathlib.Path.cwd()) as reporter,
        ):
            reporter.consume(
                RunStarted(
                    tuple(test_id for group in groups for test_id in group), seed=0
                )
            )
            for failed, passed, _ in groups:
                reporter.consume(TestResult(failed, 0.001, failure))
                reporter.consume(TestResult(passed, 0.001, None))

            deadline = time.monotonic() + 3
            contents = ""
            while time.monotonic() < deadline:
                screen.reset()
                terminal.feed(output.getvalue().replace("\n", "\r\n"))
                contents = "\n".join(screen.display)
                if "20/30 done" in contents:
                    break
                time.sleep(0.02)
            self.assertIn("20/30 done", contents)
            self.assertRegex(contents, r"… \d+ more groups")
