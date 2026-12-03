"""Interactive and flag flows in setup.sh must upgrade only when asked."""

from __future__ import annotations

import os
from pathlib import Path
import shutil
import subprocess

import pytest

ROOT = Path(__file__).resolve().parents[1]
SETUP = ROOT / "setup.sh"


def _write_executable(path: Path, body: str) -> None:
    path.write_text(f"#!/bin/bash\n{body}\n", encoding="utf-8")
    path.chmod(0o755)


def _stub_env(tmp_path: Path) -> tuple[dict[str, str], Path]:
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    log = tmp_path / "sudo.log"
    _write_executable(
        bin_dir / "sudo",
        """
printf '%s\\n' "$*" >> "$SETUP_TEST_LOG"
if [[ "$*" == "$SETUP_TEST_FAIL" ]]; then
  exit 41
fi
if [[ "$1" == mktemp ]]; then
  printf '%s\\n' /etc/ssh/sshd_config.backup.test
fi
if [[ "$*" == 'netstat -lntp' && "$SETUP_TEST_RUNNING_PROXY" == yes ]]; then
  printf '%s\\n' squid
fi
if [[ "$*" == 'test -f /etc/squid/passwd' && "$SETUP_TEST_RUNNING_PROXY" != yes ]]; then
  exit 1
fi
exit 0
""",
    )
    _write_executable(bin_dir / "systemctl", "exit 0")
    _write_executable(
        bin_dir / "curl",
        """
out=""
while [[ $# -gt 0 ]]; do
  if [[ "$1" == "-o" ]]; then
    out="$2"
    shift 2
    continue
  fi
  shift
done
if [[ -n "$out" ]]; then
  printf '%s\\n' '#!/bin/bash' > "$out"
fi
exit 0
""",
    )
    env = os.environ.copy()
    env["PATH"] = f"{bin_dir}{os.pathsep}{env.get('PATH', '')}"
    env["SETUP_TEST_LOG"] = str(log)
    env.pop("USER_PASSWORD", None)
    return env, log


def _run(
    tmp_path: Path, *args: str, stdin: str = "", fail: str = "", proxy_credentials: bool = True,
    running_proxy: bool = False,
) -> tuple[subprocess.CompletedProcess[str], list[str]]:
    env, log = _stub_env(tmp_path)
    env["SETUP_TEST_FAIL"] = fail
    env["SETUP_TEST_RUNNING_PROXY"] = "yes" if running_proxy else "no"
    for name, value in (("PROXY_USER", "demo-user"), ("PROXY_PASS", "demo-pass")):
        env.pop(name, None)
        if proxy_credentials:
            env[name] = value
    result = subprocess.run(
        ["bash", str(SETUP), *args],
        input=stdin,
        text=True,
        capture_output=True,
        cwd=tmp_path,
        env=env,
        check=False,
    )
    lines = log.read_text(encoding="utf-8").splitlines() if log.exists() else []
    return result, lines


def test_declining_every_prompt_does_not_touch_apt(tmp_path: Path) -> None:
    result, lines = _run(tmp_path, stdin="\n" * 40)

    assert result.returncode == 0, result.stderr
    assert "system package upgrades" in result.stdout
    assert "basic tools" in result.stdout
    assert result.stdout.index("system package upgrades") < result.stdout.index("basic tools")
    assert "No changes made." in result.stdout
    assert "Final Cleanup" not in result.stdout
    assert lines == []


def test_upgrade_prompt_alone_upgrades_once_then_cleans_cache(tmp_path: Path) -> None:
    answers = "\n".join(["n", "y", "n", *["n"] * 30]) + "\n"
    result, lines = _run(tmp_path, stdin=answers)

    assert result.returncode == 0, result.stderr
    assert [line for line in lines if "full-upgrade" in line] == ["apt -y full-upgrade"]
    assert "apt -y upgrade" in lines
    assert "apt clean" in lines
    assert not any("install git" in line for line in lines)


def test_basic_tools_prompt_does_not_upgrade(tmp_path: Path) -> None:
    answers = "\n".join(["n", "n", "y", *["n"] * 30]) + "\n"
    result, lines = _run(tmp_path, stdin=answers)

    assert result.returncode == 0, result.stderr
    assert any("install git tmux" in line for line in lines)
    assert not any("full-upgrade" in line or line.endswith(" upgrade") or " apt -y upgrade" in line for line in lines)
    assert "apt clean" in lines


def test_password_only_skips_cleanup(tmp_path: Path) -> None:
    answers = "\n".join(["y", *["n"] * 30]) + "\n"
    result, lines = _run(tmp_path, stdin=answers)

    assert result.returncode != 0
    assert "Final Cleanup" not in result.stdout
    assert lines == []


def test_other_flags_do_not_upgrade_by_default(tmp_path: Path) -> None:
    result, lines = _run(tmp_path, "-coolify")

    assert result.returncode == 0, result.stderr
    assert "Running: apt-update" not in result.stdout
    assert not any("full-upgrade" in line or "upgrade" in line for line in lines)


def test_apt_update_flag_upgrades_once(tmp_path: Path) -> None:
    result, lines = _run(tmp_path, "-apt-update")

    assert result.returncode == 0, result.stderr
    assert [line for line in lines if "full-upgrade" in line] == ["apt -y full-upgrade"]
    assert "apt clean" in lines


@pytest.mark.parametrize(
    ("args", "failure", "success"),
    [
        (("-apt-update",), "apt -y full-upgrade", "System packages updated successfully"),
        (("-firewall",), "ufw --force enable", "Firewall configured"),
        (("-ssh-security",), "systemctl restart ssh", "SSH security configured successfully"),
    ],
)
def test_failed_component_reports_failure(
    tmp_path: Path, args: tuple[str, ...], failure: str, success: str,
) -> None:
    result, lines = _run(tmp_path, *args, fail=failure)

    assert failure in lines
    assert result.returncode != 0
    assert success not in result.stdout
    assert "Installation completed successfully" not in result.stdout
    assert "apt clean" not in lines


def test_interactive_failure_is_not_reported_as_success(tmp_path: Path) -> None:
    result, lines = _run(tmp_path, stdin="n\ny\n", fail="apt -y full-upgrade")

    assert result.returncode != 0
    assert "Interactive VPS setup completed!" not in result.stdout
    assert "apt clean" not in lines


def test_successful_later_component_does_not_mask_failure(tmp_path: Path) -> None:
    result, lines = _run(tmp_path, "-apt-update", "-firewall", fail="apt -y full-upgrade")

    assert result.returncode != 0
    assert "ufw --force enable" in lines
    assert "Installation completed successfully" not in result.stdout
    assert "apt clean" not in lines


def test_fresh_zsh_install_preserves_an_earlier_failure(tmp_path: Path) -> None:
    env, _log = _stub_env(tmp_path)
    bin_dir = tmp_path / "bin"
    for executable in ("dirname", "grep", "which"):
        path = shutil.which(executable)
        assert path is not None
        (bin_dir / executable).symlink_to(path)
    _write_executable(bin_dir / "chsh", "exit 0")
    _write_executable(bin_dir / "fresh-zsh", "printf '%s\\n' 'zsh 5.9'")
    _write_executable(
        bin_dir / "sudo",
        """case "$*" in
  'apt -y full-upgrade') exit 41 ;;
  'apt install -y git zsh') /bin/ln -s fresh-zsh "$SETUP_TEST_BIN/zsh" ;;
esac""",
    )
    env.update(PATH=str(bin_dir), SHELL="/bin/bash", SETUP_TEST_BIN=str(bin_dir))
    env.pop("BASH_ENV", None)
    bash = shutil.which("bash")
    assert bash is not None

    result = subprocess.run(
        [bash, str(SETUP), "-apt-update", "-zsh"], env=env, cwd=tmp_path,
        capture_output=True, text=True, check=False,
    )

    assert (bin_dir / "zsh").is_symlink()
    assert result.returncode != 0
    assert "VPS setup completed with failures" in result.stderr


def test_invalid_port_aborts_before_system_changes(tmp_path: Path) -> None:
    result, lines = _run(tmp_path, "-firewall", "-ssh-port=65536")

    assert result.returncode != 0
    assert "Invalid SSH port" in result.stderr
    assert lines == []


def test_proxy_only_uses_explicit_credentials_and_does_not_upgrade(tmp_path: Path) -> None:
    result, lines = _run(tmp_path, "-proxy")

    assert result.returncode == 0, result.stderr
    assert "apt -y upgrade" not in lines
    assert "apt -y full-upgrade" not in lines
    assert "/usr/bin/htpasswd -i -c /etc/squid/passwd demo-user" in lines
    assert all("demo-pass" not in line for line in lines)


def test_running_proxy_retries_auth_without_truncating_the_password_file(tmp_path: Path) -> None:
    apply_password = "/usr/bin/htpasswd -i /etc/squid/passwd demo-user"
    result, lines = _run(tmp_path, "-proxy", running_proxy=True, fail=apply_password)

    assert result.returncode != 0
    assert apply_password in lines
    assert all("htpasswd -i -c" not in line for line in lines)
    assert "systemctl reload squid" not in lines
    assert "Installation completed successfully" not in result.stdout


@pytest.mark.parametrize("interactive", [False, True])
def test_proxy_without_credentials_aborts_before_opening_firewall(tmp_path: Path, interactive: bool) -> None:
    if interactive:
        answers = ["n"] * 20
        answers[3] = answers[12] = "y"  # Firewall and proxy
        result, lines = _run(tmp_path, stdin="\n".join(answers) + "\n", proxy_credentials=False)
    else:
        result, lines = _run(tmp_path, "-firewall", "-proxy", proxy_credentials=False)

    assert result.returncode != 0
    assert "PROXY_USER" in result.stderr and "PROXY_PASS" in result.stderr
    assert lines == []


def test_invalid_ssh_config_is_restored_without_restart(tmp_path: Path) -> None:
    result, lines = _run(tmp_path, "-ssh-security", fail="sshd -t")

    assert result.returncode != 0
    assert "sshd -t" in lines
    assert "systemctl restart ssh" not in lines
    assert "cp -p /etc/ssh/sshd_config.backup.test /etc/ssh/sshd_config" in lines


def _ufw(lines: list[str]) -> list[str]:
    return [line for line in lines if line.startswith("ufw ")]


def test_firewall_denies_incoming_and_allows_ssh(tmp_path: Path) -> None:
    result, lines = _run(tmp_path, "-firewall")

    assert result.returncode == 0, result.stderr
    assert _ufw(lines) == [
        "ufw default deny incoming",
        "ufw default allow outgoing",
        "ufw allow 22/tcp",
        "ufw --force enable",
    ]


def test_firewall_keeps_port_22_when_ssh_port_flag_differs(tmp_path: Path) -> None:
    result, lines = _run(tmp_path, "-firewall", "-ssh-port=2222")

    assert result.returncode == 0, result.stderr
    assert _ufw(lines) == [
        "ufw default deny incoming",
        "ufw default allow outgoing",
        "ufw allow 2222/tcp",
        "ufw allow 22/tcp",
        "ufw --force enable",
    ]


def test_firewall_allows_selected_proxy_and_xrdp_ports(tmp_path: Path) -> None:
    result, lines = _run(
        tmp_path,
        "-firewall",
        "-proxy",
        "-proxy-port=8080",
        "-xrdp",
        "-xrdp-port=3390",
    )

    assert result.returncode == 0, result.stderr
    assert _ufw(lines) == [
        "ufw default deny incoming",
        "ufw default allow outgoing",
        "ufw allow 22/tcp",
        "ufw allow 8080/tcp",
        "ufw allow 3390/tcp",
        "ufw --force enable",
    ]


def test_firewall_allows_the_xrdp_port_the_installer_actually_sets(tmp_path: Path) -> None:
    result, lines = _run(tmp_path, "-firewall", "-xrdp")

    assert result.returncode == 0, result.stderr
    assert "ufw allow 33899/tcp" in _ufw(lines)
    assert "ufw allow 3389/tcp" not in _ufw(lines)


def test_interactive_firewall_allows_proxy_and_xrdp_ports_it_configures(tmp_path: Path) -> None:
    answers = ["n"] * 20
    answers[3] = "y"  # firewall
    answers[12] = "y"  # proxy, moved to 31288
    answers[19] = "y"  # xrdp, moved to 33899
    result, lines = _run(tmp_path, stdin="\n".join(answers) + "\n")

    assert result.returncode == 0, result.stderr
    assert _ufw(lines) == [
        "ufw default deny incoming",
        "ufw default allow outgoing",
        "ufw allow 22/tcp",
        "ufw allow 31288/tcp",
        "ufw allow 33899/tcp",
        "ufw --force enable",
    ]


def test_help_lists_every_step_without_touching_the_host(tmp_path: Path) -> None:
    result, lines = _run(tmp_path, "--help")

    assert result.returncode == 0, result.stderr
    for step in ("-apt-update", "-fail2ban", "-bash-it", "-tailscale", "-verify-xrdp", "-ssh-port=PORT"):
        assert step in result.stdout
    assert lines == []


def test_unknown_flags_stop_before_any_step_runs(tmp_path: Path) -> None:
    result, lines = _run(tmp_path, "-apt-update", "-fail2bn", "--coolfy", "fail2ban", "-bogus=1")

    assert result.returncode == 2
    assert "Unknown option: -fail2bn (did you mean -fail2ban?)" in result.stderr
    assert "Unknown option: --coolfy (did you mean -coolify?)" in result.stderr
    assert "Unknown option: fail2ban" in result.stderr
    assert "Unknown option: -bogus=1" in result.stderr
    assert "Nothing was changed" in result.stderr
    assert lines == []


def test_double_dash_flags_and_proxy_colon_port_are_accepted(tmp_path: Path) -> None:
    result, _ = _run(tmp_path, "--proxy:8080")

    assert "Unknown option" not in result.stderr
    assert "8080" in result.stdout + result.stderr
