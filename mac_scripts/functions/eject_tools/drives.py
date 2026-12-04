from collections import defaultdict
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path
import plistlib
import re

from shared.process import CommandResult, run_process

Runner = Callable[..., CommandResult]
# Background daemons that touch every volume; diskutil is the final judge of anything else.
IGNORED = frozenset({"mds", "mds_stores", "mdsync", "fseventsd", "lsof"})


@dataclass(frozen=True, slots=True)
class Use:
    pid: int; app: str; cwd: bool; path: str; command: str

def is_external(mount: Path, run: Runner = run_process) -> bool:
    result = run(["diskutil", "info", "-plist", str(mount)])
    try: return plistlib.loads(result.stdout.encode()).get("Internal") is False
    except Exception: return False

def external_volumes(run: Runner = run_process, volumes: Path = Path("/Volumes")) -> list[Path]:
    return [v for v in sorted(volumes.iterdir()) if v.is_dir() and not v.is_symlink() and is_external(v, run)]

def _plist(argv: list[str], run: Runner) -> dict:
    try: return plistlib.loads(run(argv).stdout.encode())
    except Exception: return {}

def disk_volumes(mount: Path, run: Runner = run_process) -> list[Path]:
    """Every mounted volume on the physical disk behind `mount` (eject powers off the whole disk)."""
    whole = _plist(["diskutil", "info", "-plist", str(mount)], run).get("ParentWholeDisk")
    entries = _plist(["diskutil", "list", "-plist", "external"], run).get("AllDisksAndPartitions", [])
    if not whole or not entries: return [mount]

    def physical(entry: dict) -> str:  # APFS containers are synthesized disks backed by a physical store
        stores = entry.get("APFSPhysicalStores") or []
        return re.sub(r"s\d+$", "", stores[0]["DeviceIdentifier"]) if stores else entry["DeviceIdentifier"]

    target = next((physical(e) for e in entries if e.get("DeviceIdentifier") == whole), whole)
    mounts = {mount}
    for entry in entries:
        if physical(entry) == target:
            for part in [*entry.get("Partitions", []), *entry.get("APFSVolumes", [])]:
                if part.get("MountPoint"): mounts.add(Path(part["MountPoint"]))
    return sorted(mounts)

def owning_app(pid: int, run: Runner = run_process) -> str | None:
    """Name of the .app that owns the process (walks parents: helpers and shells map to their app)."""
    for _ in range(12):
        if pid <= 1: return None
        ppid, _, comm = run(["ps", "-o", "ppid=,comm=", "-p", str(pid)]).stdout.strip().partition(" ")
        if ".app/" in comm: return comm.split(".app/")[0].rsplit("/", 1)[-1]
        if not ppid.strip().isdigit(): return None
        pid = int(ppid)
    return None

def _relative(path: str, mounts: Sequence[Path]) -> str:
    """Path inside its volume; prefixed with the volume name when the disk has several."""
    mount = next((m for m in mounts if path == str(m) or path.startswith(f"{m}/")), None)
    if mount is None: return path
    rel = path.removeprefix(str(mount)).lstrip("/")
    return f"{mount.name}/{rel}".rstrip("/") if len(mounts) > 1 else rel

def open_files(mounts: Sequence[Path], *, self_pid: int, run: Runner = run_process) -> list[Use]:
    uses: list[Use] = []
    apps: dict[int, str] = {}
    pid, command, fd = 0, "", ""
    for line in run(["lsof", "-w", "-F", "pcfn", "+f", "--", *map(str, mounts)]).stdout.splitlines():
        tag, value = line[:1], line[1:]
        if tag == "p": pid = int(value)
        elif tag == "c": command = value
        elif tag == "f": fd = value
        elif tag == "n" and pid != self_pid and command not in IGNORED and not command.startswith("mdworker"):
            if pid not in apps: apps[pid] = owning_app(pid, run) or command
            uses.append(Use(pid, apps[pid], fd == "cwd", _relative(value, mounts), command))
    return uses

def by_app(uses: list[Use]) -> dict[str, list[Use]]:
    groups: dict[str, list[Use]] = defaultdict(list)
    for use in uses: groups[use.app].append(use)
    return dict(groups)
