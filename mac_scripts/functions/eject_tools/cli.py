from collections.abc import Callable, Sequence
import os
from pathlib import Path
from subprocess import TimeoutExpired
import sys
from typing import NoReturn

from shared.process import run_process

from .drives import Runner, by_app, disk_volumes, external_volumes, is_external, open_files
from .ui import EjectUi

DISKUTIL = "/usr/sbin/diskutil"

def _exec(path: str, argv: list[str]) -> NoReturn:
    os.execv(path, argv)

def _resolve(target: str | None, ui: EjectUi, run: Runner, input_fn: Callable[[str], str]) -> Path | None:
    if target:
        mount = Path(target) if "/" in target else Path("/Volumes") / target
        if mount.is_dir() and is_external(mount, run): return mount.resolve()
        ui.error(f"Not a mounted external volume: {target}")
        return None
    volumes = external_volumes(run)
    if not volumes:
        ui.error("No external volume is mounted")
        return None
    if len(volumes) == 1: return volumes[0]
    for index, volume in enumerate(volumes, 1): ui.line(f"  {index}) {volume.name}")
    choice = input_fn(ui.choose_prompt(len(volumes))).strip()
    if choice.isdigit() and 1 <= int(choice) <= len(volumes): return volumes[int(choice) - 1]
    ui.error("Invalid choice")
    return None

def run_cli(
    argv: Sequence[str],
    *,
    ui: EjectUi | None = None,
    run: Runner = run_process,
    input_fn: Callable[[str], str] = input,
    exec_fn: Callable[[str, list[str]], object] = _exec,
    cwd_fn: Callable[[], Path] = Path.cwd,
    chdir_fn: Callable[[str], None] = os.chdir,
    self_pid: int | None = None,
) -> int:
    ui = ui or EjectUi(sys.stdout, sys.stderr)
    args = list(argv)
    if args[:1] in (["help"], ["-h"], ["--help"]):
        ui.usage()
        return 0
    list_only = "-l" in args or "--list" in args
    rest = [a for a in args if a not in ("-l", "--list")]
    if len(rest) > 1 or (rest and rest[0].startswith("-")):
        ui.error(f"Unknown arguments: {' '.join(rest)}. Run 'ej --help' for usage.")
        return 1
    begun = False
    watchman_attempted = False
    try:
        mount = _resolve(rest[0] if rest else None, ui, run, input_fn)
        if mount is None: return 1
        ui.begin(mount.name)
        begun = True
        volumes = disk_volumes(mount, run)  # the whole disk goes away, not just this volume
        if any(cwd_fn().is_relative_to(v) for v in volumes): chdir_fn("/")  # this process must not pin the drive
        if "Running = 1" in run(["tmutil", "status"]).stdout:
            ui.item("Time Machine is running; wait if it backs up to this drive", tone="warning")
        while uses := open_files(volumes, self_pid=self_pid or os.getpid(), run=run):
            if not list_only and not watchman_attempted and any(use.command == "watchman" for use in uses):
                watchman_attempted = True
                ui.step("Stopping Watchman...")
                try:
                    run(["watchman", "--no-spawn", "shutdown-server"], timeout=3)
                except (OSError, TimeoutExpired):
                    ui.item("Could not complete Watchman shutdown", tone="warning")
                continue
            ui.busy(by_app(uses))
            if list_only: return 1
            if input_fn(ui.retry_prompt()).strip().lower().startswith("q"):
                ui.end("Cancelled")
                return 1
    except (EOFError, KeyboardInterrupt):
        if begun: ui.end("Cancelled")
        return 130
    ui.clear()
    if list_only:
        ui.end()
        return 0
    ui.step("Flushing and ejecting...")
    ui.end()
    run(["sync"], capture=False)
    # Replace this process (its interpreter/libs may live on the drive) with diskutil.
    try: exec_fn(DISKUTIL, ["diskutil", "eject", str(mount)])
    except OSError as exc:
        ui.error(f"Could not run diskutil: {exc}")
        return 1
    return 0

def main() -> NoReturn:
    raise SystemExit(run_cli(sys.argv[1:]))

if __name__ == "__main__":
    main()
