from shared.ui import FrameUi

from .drives import Use


class EjectUi(FrameUi):
    def usage(self) -> None:
        self.title("EJ")
        self.step("Usage: ej [-l] [NAME | /mount/path]")
        self.command("ej", "Eject the external volume (pick one if several)")
        self.command("ej NAME", "Eject /Volumes/NAME")
        self.command("ej -l", "Only list what is using the drive")
        self.command("ej (help | -h | --help)", "Show this help")
        self.section("Notes")
        self.note("Lists apps holding files on the drive and waits for you to close them; never kills anything.")
        self.note("Wrap-up: sync, then diskutil eject. Unplug only after diskutil says the disk is ejected.")
        self.end()

    def begin(self, name: str) -> None:
        self.title("EJ")
        self.step(f"Eject {name}")

    def choose_prompt(self, count: int) -> str:
        return self.prompt_text(f"Volume [1-{count}]: ")

    def busy(self, groups: dict[str, list[Use]]) -> None:
        self.section("Close these before unplugging:")
        for app, uses in groups.items():
            pids = ", ".join(str(p) for p in dict.fromkeys(u.pid for u in uses))
            self.item(f"{app} (pid {pids}) · {len(uses)} open", tone="warning")
            for use in uses[:3]:
                self.detail(f"{'[cwd] ' if use.cwd else ''}{use.path or '(drive root)'}")
        if any(u.cwd for uses in groups.values() for u in uses):
            self.note("[cwd] = a shell or app is sitting inside the drive: run `cd ~` there, or close it")

    def retry_prompt(self) -> str:
        return self.prompt_text("Close them, then Enter to re-check (q = cancel): ")

    def clear(self) -> None:
        self.step("Nothing is using the drive")
