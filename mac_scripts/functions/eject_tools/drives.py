from collections import defaultdict
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
import plistlib

from shared.process import CommandResult, run_process

Runner = Callable[..., CommandResult]
# Background daemons that touch every volume; diskutil is the final judge of anything else.
IGNORED = frozenset({"mds", "mds_stores", "mdsync", "fseventsd", "lsof"})


@dataclass(frozen=True, slots=True)
class Use:
    pid: int; app: str; cwd: bool; path: str

def is_external(mount: Path, run: Runner = run_process) -> bool:
    result = run(["diskutil", "info", "-plist", str(mount)])
    try: return plistlib.loads(result.stdout.encode()).get("Internal") is False
    except Exception: return False

def external_volumes(run: Runner = run_process, volumes: Path = Path("/Volumes")) -> list[Path]:
    return [v for v in sorted(volumes.iterdir()) if v.is_dir() and not v.is_symlink() and is_external(v, run)]

def owning_app(pid: int, run: Runner = run_process) -> str | None:
    """Name of the .app that owns the process (walks parents: helpers and shells map to their app)."""
    for _ in range(12):
        if pid <= 1: return None
        ppid, _, comm = run(["ps", "-o", "ppid=,comm=", "-p", str(pid)]).stdout.strip().partition(" ")
        if ".app/" in comm: return comm.split(".app/")[0].rsplit("/", 1)[-1]
        if not ppid.strip().isdigit(): return None
        pid = int(ppid)
    return None

def open_files(mount: Path, *, self_pid: int, run: Runner = run_process) -> list[Use]:
    uses: list[Use] = []
    apps: dict[int, str] = {}
    pid, command, fd = 0, "", ""
    for line in run(["lsof", "-w", "-F", "pcfn", "+f", "--", str(mount)]).stdout.splitlines():
        tag, value = line[:1], line[1:]
        if tag == "p": pid = int(value)
        elif tag == "c": command = value
        elif tag == "f": fd = value
        elif tag == "n" and pid != self_pid and command not in IGNORED and not command.startswith("mdworker"):
            if pid not in apps: apps[pid] = owning_app(pid, run) or command
            uses.append(Use(pid, apps[pid], fd == "cwd", value.removeprefix(str(mount)).lstrip("/")))
    return uses

def by_app(uses: list[Use]) -> dict[str, list[Use]]:
    groups: dict[str, list[Use]] = defaultdict(list)
    for use in uses: groups[use.app].append(use)
    return dict(groups)
