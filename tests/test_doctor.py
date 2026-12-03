from pathlib import Path
import subprocess

REPO_ROOT = Path(__file__).resolve().parents[1]
DOCTOR = REPO_ROOT / "scripts" / "doctor"


def _stub(bin_dir: Path, name: str, body: str) -> None:
    path = bin_dir / name
    path.write_text(f"#!/bin/sh\n{body}\n", encoding="utf-8")
    path.chmod(0o755)


def _run(tmp_path: Path, *args: str, brew_ok: bool = True, zshrc: bool = True) -> subprocess.CompletedProcess[str]:
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir(exist_ok=True)
    _stub(bin_dir, "brew", "exit 0" if brew_ok else
          'case "$*" in *--verbose*) echo "→ Formula zoxide needs to be installed.";; esac; exit 1')
    _stub(bin_dir, "uv", "exit 0")
    _stub(bin_dir, "npx", "exit 0")
    home = tmp_path / "home"
    (home / "cfg").mkdir(parents=True, exist_ok=True)
    (home / ".zshrc").write_text(f'source "{REPO_ROOT}/mac_init/load.zsh"\n' if zshrc else "", encoding="utf-8")
    env = {
        "HOME": str(home),
        "PATH": f"{bin_dir}:{REPO_ROOT / 'mac_scripts'}:/usr/bin:/bin",
        "CLOUD_UTILS_CONFIG_DIR": str(home / "cfg"),
    }
    return subprocess.run(["zsh", str(DOCTOR), *args], capture_output=True, text=True, env=env, check=False)


def test_ready_machine_passes(tmp_path: Path) -> None:
    result = _run(tmp_path)
    assert result.returncode == 0, result.stdout + result.stderr
    assert "cloud-utils is ready" in result.stdout


def test_missing_packages_and_shell_line_are_reported_with_fixes(tmp_path: Path) -> None:
    result = _run(tmp_path, brew_ok=False, zshrc=False)
    assert result.returncode == 1
    assert "Missing Brewfile packages: zoxide" in result.stdout
    assert "brew bundle --file=" in result.stdout
    assert f'source "{REPO_ROOT}/mac_init/load.zsh"' in result.stdout
    assert "2 problem(s) found" in result.stdout


def test_unknown_option_is_rejected(tmp_path: Path) -> None:
    result = _run(tmp_path, "--bogus")
    assert result.returncode == 2
    assert "Unknown option: --bogus" in result.stderr
