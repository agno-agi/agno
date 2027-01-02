"""Tests for ShellTools confirmation gating, tail handling, and shell output decoding.

ShellTools.run_shell_command executes an arbitrary List[str] command — an RCE
sink under prompt injection. The toolkit's requires_confirmation_tools gates it
behind human approval; these tests lock that documented pattern and guard the
kwargs passthrough against regressions.
"""

import locale
import sys
import tempfile

from agno.tools.shell import ShellTools


def test_shell_tools_registered_by_default():
    """run_shell_command is registered by default (existing contract preserved)."""
    tools = ShellTools()
    assert "run_shell_command" in tools.functions


def test_unrestricted_by_default_runs_command():
    """Default mode executes commands — backward compatible."""
    with tempfile.TemporaryDirectory() as tmp_dir:
        tools = ShellTools(base_dir=tmp_dir)
        assert "hello" in tools.run_shell_command(["echo", "hello"])


def test_requires_confirmation_tools_gates_run_shell_command():
    """The documented HITL pattern marks run_shell_command for confirmation."""
    tools = ShellTools(requires_confirmation_tools=["run_shell_command"])
    assert tools.functions["run_shell_command"].requires_confirmation is True


def test_run_shell_command_zero_tail_returns_empty():
    """tail=0 asks for no lines; [-0:] slicing returns the whole output instead."""
    with tempfile.TemporaryDirectory() as tmp_dir:
        tools = ShellTools(base_dir=tmp_dir)
        out = tools.run_shell_command(
            [sys.executable, "-c", "import sys; sys.stdout.write(chr(97) + chr(10) + chr(98) + chr(10) + chr(99))"],
            tail=0,
        )
        assert out == ""


def test_run_shell_command_positive_tail_returns_last_lines():
    with tempfile.TemporaryDirectory() as tmp_dir:
        tools = ShellTools(base_dir=tmp_dir)
        out = tools.run_shell_command(
            [sys.executable, "-c", "import sys; sys.stdout.write(chr(97) + chr(10) + chr(98) + chr(10) + chr(99))"],
            tail=2,
        )
        assert out == "b" + chr(10) + "c"


def test_utils_shell_zero_tail_returns_empty():
    from agno.utils.shell import run_shell_command as util_run_shell_command

    out = util_run_shell_command(
        [sys.executable, "-c", "import sys; sys.stdout.write(chr(97) + chr(10) + chr(98) + chr(10) + chr(99))"], tail=0
    )
    assert out == ""


def test_run_shell_command_non_utf8_bytes_do_not_error(monkeypatch):
    """Undecodable stdout must not fail the call (#11580)."""
    # Pin the locale: on a cp1252 machine (e.g. Windows CI) the byte would
    # otherwise decode as e-acute and this assertion would fail.
    monkeypatch.setattr(locale, "getpreferredencoding", lambda do_setlocale=False: "ascii")
    with tempfile.TemporaryDirectory() as tmp_dir:
        tools = ShellTools(base_dir=tmp_dir)
        out = tools.run_shell_command(
            [sys.executable, "-c", "import sys; sys.stdout.buffer.write(b'caf' + bytes([0xE9]))"]
        )
        assert out == "caf\ufffd"
        assert not out.startswith("Error")


def test_utils_shell_non_utf8_bytes_do_not_error(monkeypatch):
    """Undecodable stdout must not fail the utils helper (#11580)."""
    # Pin the locale: on a cp1252 machine (e.g. Windows CI) the byte would
    # otherwise decode as e-acute and this assertion would fail.
    monkeypatch.setattr(locale, "getpreferredencoding", lambda do_setlocale=False: "ascii")
    from agno.utils.shell import run_shell_command as util_run_shell_command

    out = util_run_shell_command([sys.executable, "-c", "import sys; sys.stdout.buffer.write(b'caf' + bytes([0xE9]))"])
    assert out == "caf\ufffd"
    assert not out.startswith("Error")
