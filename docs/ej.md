# ej

Safely eject an external drive before closing the Mac and unplugging it.

```bash
ej               # the only external volume, or pick from a list
ej NAME          # /Volumes/NAME (or a mount path)
ej -l            # only list what is using the drive
ej -h
```

Steps:

1. Lists every app holding files on the physical disk, across all its volumes (eject powers the whole disk off; paths show the volume name when there are several). Apps are grouped by owning `.app`: (`lsof`), grouped by owning `.app`
   (helpers and terminal shells map to Terminal, Code, …) with sample paths.
   `[cwd]` means a process is sitting in a folder on the drive (e.g. another terminal tab): run `cd ~` there.
2. If Watchman is using the drive, requests a graceful shutdown once and re-checks automatically.
   This pauses file watching for all projects using that Watchman server. Close any remaining
   blockers, then press Enter to re-check or `q` to cancel. `ej -l` only reports blockers.
3. When clear: warns if Time Machine is running, runs `sync`, then replaces itself with
   `diskutil eject`. Unplug only after diskutil prints `Disk … ejected`; if it refuses,
   it names the process that blocked it.

Requires the repository `.venv` (`uv sync --locked`), like `2fa` and `gt`.

The repo may live on the drive being ejected, so `ej` takes care not to pin it: it moves
its own working directory to `/`, and the final eject `exec`s `diskutil` so no interpreter
or library file from the drive stays open. The `ej` function in `mac_init/alias` also
`cd`s your shell to `~` when it is under `/Volumes` (a shell standing on the drive blocks eject).
