import io
import os
from pathlib import Path
import subprocess

from shared.launch import PlainStream, wants_color

REPO_ROOT = Path(__file__).resolve().parents[1]


class _Tty(io.StringIO):
    def isatty(self) -> bool:
        return True


def test_color_follows_tty_no_color_and_force_color() -> None:
    assert wants_color(_Tty(), {})
    assert not wants_color(io.StringIO(), {})
    assert not wants_color(_Tty(), {"NO_COLOR": "1"})
    assert wants_color(io.StringIO(), {"FORCE_COLOR": "1"})
    assert not wants_color(io.StringIO(), {"NO_COLOR": "1", "FORCE_COLOR": "1"})


def test_plain_stream_strips_only_color_codes() -> None:
    target = io.StringIO()
    stream = PlainStream(target)
    stream.write("\033[42m\033[30m GT \033[39m\033[49m \033[97mrow\033[0m \033[2K")
    assert target.getvalue() == " GT  row \033[2K"
    assert stream.getvalue() == target.getvalue()


def test_no_color_on_a_terminal_keeps_the_cursor_row_visible_as_bold() -> None:
    target = _Tty()
    PlainStream(target).write("\033[90mother\033[39m \033[97mcursor\033[39m")
    assert target.getvalue() == "other\033[22m \033[1mcursor\033[22m"


def _run(name: str, *args: str, **extra: str) -> subprocess.CompletedProcess[str]:
    env = {k: v for k, v in os.environ.items() if k not in {"NO_COLOR", "FORCE_COLOR"}} | extra
    return subprocess.run(
        [str(REPO_ROOT / "mac_scripts" / name), *args], capture_output=True, text=True, env=env, check=False
    )


def test_piped_help_has_no_color_unless_forced() -> None:
    assert "\033[" not in _run("gt", "--help").stdout
    assert "\033[" in _run("gt", "--help", FORCE_COLOR="1").stdout
