import io
from pathlib import Path
import plistlib
from subprocess import TimeoutExpired

from shared.process import CommandResult

import eject_tools.cli as cli
from eject_tools.cli import DISKUTIL, run_cli
from eject_tools.ui import EjectUi

MOUNT = Path("/Volumes/X")


class Env:
    def __init__(self, lsof: list[str], answers: list[str] | None = None) -> None:
        self.lsof, self.answers, self.calls, self.execs, self.chdirs = list(lsof), list(answers or []), [], [], []
        self.out, self.err = io.StringIO(), io.StringIO()
        self.ui = EjectUi(self.out, self.err)
        self.shutdowns = []

    def run(self, argv, **_kw) -> CommandResult:
        self.calls.append(argv[0])
        if argv[0] == "diskutil":
            return CommandResult(0, plistlib.dumps({"Internal": False}).decode())
        if argv[0] == "lsof":
            return CommandResult(0, self.lsof.pop(0) if self.lsof else "")
        if argv[0] == "ps":
            return CommandResult(0, " 1 /Applications/Code.app/Contents/MacOS/Code")
        if argv[0] == "watchman":
            self.shutdowns.append(argv)
        return CommandResult(0, "")

    def input(self, _prompt: str) -> str:
        if not self.answers: raise EOFError
        return self.answers.pop(0)

    def go(self, argv: list[str], cwd: Path = Path("/home")) -> int:
        return run_cli(
            argv, ui=self.ui, run=self.run, input_fn=self.input, cwd_fn=lambda: cwd,
            exec_fn=lambda path, args: self.execs.append((path, args)), chdir_fn=self.chdirs.append, self_pid=0,
        )


BUSY = "p7\ncCode\nf9\nn/Volumes/X/proj/a.txt\n"
WATCHMAN = "p8\ncwatchman\nf9\nn/Volumes/X/proj\n"


def test_help_and_bad_args() -> None:
    env = Env([])
    assert env.go(["-h"]) == 0 and "Usage: ej" in env.out.getvalue()
    assert env.go(["--nope"]) == 1 and "Unknown arguments" in env.err.getvalue()


def test_clean_drive_syncs_then_execs_diskutil(tmp_path: Path) -> None:
    (tmp_path / "X").mkdir()
    env = Env([])
    assert env.go([str(tmp_path / "X")], cwd=tmp_path / "X" / "sub") == 0
    assert env.chdirs == ["/"]
    assert "sync" in env.calls
    assert env.execs == [(DISKUTIL, ["diskutil", "eject", str((tmp_path / "X").resolve())])]


def test_busy_then_cleared_waits_for_enter(tmp_path: Path) -> None:
    (tmp_path / "X").mkdir()
    env = Env([BUSY, ""], answers=[""])
    assert env.go([str(tmp_path / "X")]) == 0
    assert "Code (pid 7)" in env.out.getvalue() and "proj/a.txt" in env.out.getvalue()
    assert len(env.execs) == 1
    assert not env.shutdowns


def test_watchman_is_stopped_without_waiting_for_input(tmp_path: Path) -> None:
    env = Env([WATCHMAN, ""])
    assert env.go([str(tmp_path)]) == 0
    assert env.shutdowns == [["watchman", "--no-spawn", "shutdown-server"]]
    scan = env.calls.index("lsof")
    assert env.calls[scan:].count("lsof") == 2
    assert env.calls.index("watchman") < env.calls.index("lsof", scan + 1) < env.calls.index("sync")
    assert env.execs


def test_list_only_reports_watchman_without_stopping_it(tmp_path: Path) -> None:
    env = Env([WATCHMAN])
    assert env.go(["-l", str(tmp_path)]) == 1
    assert "pid 8" in env.out.getvalue()
    assert not env.shutdowns and not env.execs


def test_watchman_shutdown_keeps_waiting_for_other_blockers(tmp_path: Path) -> None:
    env = Env([WATCHMAN + BUSY, BUSY], answers=["q"])
    assert env.go([str(tmp_path)]) == 1
    assert "Code (pid 7)" in env.out.getvalue()
    assert env.shutdowns and not env.execs


def test_watchman_shutdown_timeout_falls_back_to_reporting_the_blocker(tmp_path: Path) -> None:
    env = Env([WATCHMAN, WATCHMAN, WATCHMAN], answers=["", "q"])
    run = env.run

    def time_out(argv, **kwargs):
        result = run(argv, **kwargs)
        if argv[0] == "watchman":
            assert kwargs["timeout"] > 0
            raise TimeoutExpired(argv, kwargs["timeout"])
        return result

    env.run = time_out
    assert env.go([str(tmp_path)]) == 1
    assert "pid 8" in env.out.getvalue()
    assert len(env.shutdowns) == 1 and not env.execs


def test_busy_cancel_and_eof_and_list_only(tmp_path: Path) -> None:
    (tmp_path / "X").mkdir()
    target = str(tmp_path / "X")
    env = Env([BUSY], answers=["q"])
    assert env.go([target]) == 1 and not env.execs
    env = Env([BUSY])
    assert env.go([target]) == 130 and not env.execs
    env = Env([BUSY])
    assert env.go(["-l", target]) == 1 and not env.execs
    env = Env([])
    assert env.go(["-l", target]) == 0 and not env.execs


def test_ctrl_c_closes_the_frame_and_exec_failure_is_reported(tmp_path: Path) -> None:
    (tmp_path / "X").mkdir()
    env = Env([BUSY])
    env.input = lambda _prompt: (_ for _ in ()).throw(KeyboardInterrupt())
    assert env.go([str(tmp_path / "X")]) == 130 and "Cancelled" in env.out.getvalue()
    env = Env([])
    def boom(path, args): raise OSError("no such file")
    code = run_cli(
        [str(tmp_path / "X")], ui=env.ui, run=env.run, exec_fn=boom, cwd_fn=lambda: Path("/home"), self_pid=0,
    )
    assert code == 1 and "Could not run diskutil" in env.err.getvalue()


def test_cwd_hint_and_other_volumes_of_the_disk(tmp_path: Path) -> None:
    (tmp_path / "X").mkdir()
    env = Env(["p7\ncvim\nfcwd\nn/Volumes/X\n", ""], answers=[""])
    assert env.go([str(tmp_path / "X")]) == 0 and "cd ~" in env.out.getvalue()


def test_time_machine_warning(tmp_path: Path) -> None:
    (tmp_path / "X").mkdir()
    env = Env([])
    original = env.run
    env.run = lambda argv, **kw: CommandResult(0, "Running = 1") if argv[0] == "tmutil" else original(argv, **kw)
    assert env.go([str(tmp_path / "X")]) == 0 and "Time Machine" in env.out.getvalue()


def test_unknown_target_is_rejected() -> None:
    env = Env([])
    assert env.go(["/nonexistent-volume"]) == 1 and "Not a mounted external volume" in env.err.getvalue()
    assert env.go(["nonexistent-volume"]) == 1


def test_autodetect_none_one_many(monkeypatch, tmp_path: Path) -> None:
    env = Env([])
    monkeypatch.setattr(cli, "external_volumes", lambda run: [])
    assert env.go([]) == 1 and "No external volume" in env.err.getvalue()
    monkeypatch.setattr(cli, "external_volumes", lambda run: [tmp_path])
    assert env.go([]) == 0 and env.execs
    monkeypatch.setattr(cli, "external_volumes", lambda run: [tmp_path / "a", tmp_path / "b"])
    (tmp_path / "b").mkdir()
    env = Env([], answers=["2"])
    assert env.go([]) == 0
    assert env.execs[0][1][-1] == str((tmp_path / "b").resolve())
    env = Env([], answers=["9"])
    assert env.go([]) == 1 and "Invalid choice" in env.err.getvalue()
