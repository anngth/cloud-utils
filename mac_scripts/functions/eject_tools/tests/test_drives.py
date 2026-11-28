from pathlib import Path
import plistlib

from shared.process import CommandResult

from eject_tools.drives import Use, by_app, external_volumes, is_external, open_files, owning_app

MOUNT = Path("/Volumes/X")


class FakeRun:
    def __init__(self, table: dict[tuple[str, ...], str]) -> None:
        self.table, self.calls = table, []

    def __call__(self, argv, **_kw) -> CommandResult:
        self.calls.append(tuple(argv))
        key = next((k for k in self.table if tuple(argv[: len(k)]) == k), None)
        return CommandResult(0, self.table[key] if key else "")


def _info(internal: bool) -> str:
    return plistlib.dumps({"Internal": internal}).decode()


def test_is_external_reads_internal_flag_and_tolerates_garbage() -> None:
    assert is_external(MOUNT, FakeRun({("diskutil",): _info(False)}))
    assert not is_external(MOUNT, FakeRun({("diskutil",): _info(True)}))
    assert not is_external(MOUNT, FakeRun({("diskutil",): "not a plist"}))


def test_external_volumes_skips_symlinks_files_and_internal(tmp_path: Path) -> None:
    (tmp_path / "ext").mkdir()
    (tmp_path / "int").mkdir()
    (tmp_path / "file").write_text("")
    (tmp_path / "Macintosh HD").symlink_to("/")

    def run(argv, **_kw) -> CommandResult:
        return CommandResult(0, _info(argv[-1].endswith("/int")))

    assert external_volumes(run, tmp_path) == [tmp_path / "ext"]


def test_owning_app_walks_parents() -> None:
    ps = ("ps", "-o", "ppid=,comm=", "-p")
    table = {
        (*ps, "10"): " 5 /bin/zsh",
        (*ps, "5"): " 1 /Applications/Foo Bar.app/Contents/MacOS/Foo",
    }

    def run(argv, **_kw) -> CommandResult:
        return CommandResult(0, table.get(tuple(argv), ""))

    assert owning_app(10, run) == "Foo Bar"
    assert owning_app(1, run) is None
    assert owning_app(99, run) is None


def test_open_files_parses_lsof_and_filters() -> None:
    lsof = "\n".join([
        "p1", "cmds", "f4", "n/Volumes/X/a",
        "p2", "cvim", "fcwd", "n/Volumes/X",
        "p3", "cself", "f5", "n/Volumes/X/b",
        "p4", "cmdworker_shared", "f5", "n/Volumes/X/c",
    ])
    run = FakeRun({("lsof",): lsof})
    # mds ignored, mdworker ignored, self pid ignored; vim kept with cwd flag and command-name fallback
    assert open_files(MOUNT, self_pid=3, run=run) == [Use(2, "vim", True, "")]


def test_by_app_groups() -> None:
    uses = [Use(1, "A", False, "x"), Use(2, "B", True, ""), Use(3, "A", False, "y")]
    assert {k: len(v) for k, v in by_app(uses).items()} == {"A": 2, "B": 1}
