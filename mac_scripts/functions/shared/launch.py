# Entry point of every mac_scripts command: apply the color policy, then run the tool.
from collections.abc import Mapping
import os
from pathlib import Path
import re
import runpy
import sys

from .streams import is_tty

_SGR = re.compile(r"\033\[([0-9;]*)m")
_BOLD = {"97": "\033[1m", "39": "\033[22m", "0": "\033[0m"}  # NO_COLOR on a TTY: the white cursor row turns bold
class PlainStream:
    def __init__(self, stream: object) -> None: self._stream, self._keep = stream, _BOLD if is_tty(stream) else {}
    def write(self, text: str) -> object:
        return self._stream.write(_SGR.sub(lambda m: self._keep.get(m[1], ""), text))  # type: ignore[attr-defined]
    def __getattr__(self, name: str) -> object: return getattr(self._stream, name)
def wants_color(stream: object, env: Mapping[str, str]) -> bool:
    if env.get("NO_COLOR"): return False  # https://no-color.org
    return bool(env.get("FORCE_COLOR")) or is_tty(stream)
def main(argv: list[str]) -> None:
    for name in ("stdout", "stderr"):
        if not wants_color(getattr(sys, name), os.environ): setattr(sys, name, PlainStream(getattr(sys, name)))
    target, sys.argv = argv[1], argv[1:]
    if Path(target).is_dir(): runpy.run_path(target, run_name="__main__")
    else: runpy.run_module(target, run_name="__main__", alter_sys=True)
if __name__ == "__main__": main(sys.argv)
