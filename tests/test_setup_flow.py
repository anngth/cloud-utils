"""Interactive and flag flows in setup.sh must upgrade only when asked."""

from __future__ import annotations

import os
from pathlib import Path
import subprocess

import pytest

ROOT = Path(__file__).resolve().parents[1]
SETUP = ROOT / "setup.sh"


def _write_executable(path: Path, body: str) -> None:
    path.write_text(f"#!/bin/bash\n{body}\n", encoding="utf-8")
    path.chmod(0o755)


def _stub_env(tmp_path: Path, *, authorized_keys: bool = True) -> tuple[dict[str, str], Path]:
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    if authorized_keys:
        ssh_dir = tmp_path / ".ssh"
        ssh_dir.mkdir()
        (ssh_dir / "authorized_keys").write_text("ssh-ed25519 AAAA test@host\n", encoding="utf-8")
    log = tmp_path / "sudo.log"
    tee_log = tmp_path / "tee.log"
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
if [[ "$1" == tee ]]; then
  {
    printf '=== %s ===\\n' "$*"
    cat
  } >> "$SETUP_TEST_TEE_LOG"
  exit 0
fi
if [[ "$*" == 'ss -lntp' && "$SETUP_TEST_RUNNING_PROXY" == yes ]]; then
  printf '%s\\n' squid
fi
if [[ "$1" == docker && "$2" == ps && "$SETUP_TEST_RUNNING_COOLIFY" == yes ]]; then
  printf '%s\\n' coolify
fi
if [[ "$*" == 'test -f /etc/squid/passwd' && "$SETUP_TEST_RUNNING_PROXY" != yes ]]; then
  exit 1
fi
if [[ "$*" == 'test -f /etc/squid/squid.conf.orig' ]]; then
  exit 1
fi
if [[ "$*" == 'test -d /etc/ssh/sshd_config.d' || "$*" == 'test -d /etc/fail2ban/jail.d' ]]; then
  exit 0
fi
if [[ "$*" == 'test -f /etc/ssh/sshd_config.d/00-security.conf' ]]; then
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
    env["HOME"] = str(tmp_path)
    env["PATH"] = f"{bin_dir}{os.pathsep}{env.get('PATH', '')}"
    env["SETUP_TEST_LOG"] = str(log)
    env["SETUP_TEST_TEE_LOG"] = str(tee_log)
    return env, log


def _run(
    tmp_path: Path, *args: str, stdin: str = "", fail: str = "", proxy_credentials: bool = True,
    running_proxy: bool = False, running_coolify: bool = False, authorized_keys: bool = True,
) -> tuple[subprocess.CompletedProcess[str], list[str]]:
    env, log = _stub_env(tmp_path, authorized_keys=authorized_keys)
    env["SETUP_TEST_FAIL"] = fail
    env["SETUP_TEST_RUNNING_PROXY"] = "yes" if running_proxy else "no"
    env["SETUP_TEST_RUNNING_COOLIFY"] = "yes" if running_coolify else "no"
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
    answers = "\n".join(["y", "n", *["n"] * 30]) + "\n"
    result, lines = _run(tmp_path, stdin=answers)

    assert result.returncode == 0, result.stderr
    assert [line for line in lines if "full-upgrade" in line] == [
        "DEBIAN_FRONTEND=noninteractive NEEDRESTART_MODE=a apt -y -o Dpkg::Options::=--force-confold full-upgrade"
    ]
    assert "DEBIAN_FRONTEND=noninteractive NEEDRESTART_MODE=a apt clean" in lines
    assert not any("install git" in line for line in lines)


def test_basic_tools_prompt_does_not_upgrade(tmp_path: Path) -> None:
    answers = "\n".join(["n", "y", *["n"] * 30]) + "\n"
    result, lines = _run(tmp_path, stdin=answers)

    assert result.returncode == 0, result.stderr
    assert any("install git tmux" in line for line in lines)
    assert not any("build-essential" in line for line in lines)
    assert not any("autoclean" in line for line in lines)
    assert not any("full-upgrade" in line or line.endswith(" upgrade") or " apt -y upgrade" in line for line in lines)
    assert "DEBIAN_FRONTEND=noninteractive NEEDRESTART_MODE=a apt clean" in lines


def test_ssh_security_only_skips_cleanup(tmp_path: Path) -> None:
    answers = ["n"] * 8
    answers[2] = "y"  # ssh_security
    result, lines = _run(tmp_path, stdin="\n".join(answers) + "\n")

    assert result.returncode == 0, result.stderr
    assert "Final Cleanup" not in result.stdout
    assert "DEBIAN_FRONTEND=noninteractive NEEDRESTART_MODE=a apt clean" not in lines


def test_other_flags_do_not_upgrade_by_default(tmp_path: Path) -> None:
    result, lines = _run(tmp_path, "-coolify")

    assert result.returncode == 0, result.stderr
    assert "Running: apt-update" not in result.stdout
    assert not any("full-upgrade" in line or "upgrade" in line for line in lines)


def test_apt_update_flag_upgrades_once(tmp_path: Path) -> None:
    result, lines = _run(tmp_path, "-apt-update")

    assert result.returncode == 0, result.stderr
    assert [line for line in lines if "full-upgrade" in line] == [
        "DEBIAN_FRONTEND=noninteractive NEEDRESTART_MODE=a apt -y -o Dpkg::Options::=--force-confold full-upgrade"
    ]
    assert "DEBIAN_FRONTEND=noninteractive NEEDRESTART_MODE=a apt clean" in lines


@pytest.mark.parametrize(
    ("args", "failure", "success"),
    [
        (
            ("-apt-update",),
            "DEBIAN_FRONTEND=noninteractive NEEDRESTART_MODE=a apt -y -o Dpkg::Options::=--force-confold full-upgrade",
            "System packages updated successfully",
        ),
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
    assert "DEBIAN_FRONTEND=noninteractive NEEDRESTART_MODE=a apt clean" not in lines


def test_interactive_failure_is_not_reported_as_success(tmp_path: Path) -> None:
    result, lines = _run(
        tmp_path,
        stdin="y\n",
        fail="DEBIAN_FRONTEND=noninteractive NEEDRESTART_MODE=a apt -y -o Dpkg::Options::=--force-confold full-upgrade",
    )

    assert result.returncode != 0
    assert "Interactive VPS setup completed!" not in result.stdout
    assert "DEBIAN_FRONTEND=noninteractive NEEDRESTART_MODE=a apt clean" not in lines


def test_successful_later_component_does_not_mask_failure(tmp_path: Path) -> None:
    result, lines = _run(
        tmp_path,
        "-apt-update",
        "-ssh-security",
        fail="DEBIAN_FRONTEND=noninteractive NEEDRESTART_MODE=a apt -y -o Dpkg::Options::=--force-confold full-upgrade",
    )

    assert result.returncode != 0
    assert "systemctl restart ssh" in lines
    assert "Installation completed successfully" not in result.stdout
    assert "DEBIAN_FRONTEND=noninteractive NEEDRESTART_MODE=a apt clean" not in lines


def test_invalid_port_aborts_before_system_changes(tmp_path: Path) -> None:
    result, lines = _run(tmp_path, "-proxy", "-proxy-port=65536")

    assert result.returncode != 0
    assert "Invalid proxy port" in result.stderr
    assert lines == []


def test_proxy_only_uses_explicit_credentials_and_does_not_upgrade(tmp_path: Path) -> None:
    result, lines = _run(tmp_path, "-proxy")

    assert result.returncode == 0, result.stderr
    assert "apt -y upgrade" not in lines
    assert "apt -y full-upgrade" not in lines
    assert "DEBIAN_FRONTEND=noninteractive NEEDRESTART_MODE=a apt install -y squid apache2-utils" in lines
    assert not any("net-tools" in line for line in lines)
    assert "squid -k parse" in lines
    assert "systemctl enable squid" in lines
    assert "systemctl restart squid" in lines
    assert "/usr/bin/htpasswd -i -c /etc/squid/passwd demo-user" in lines
    assert all("demo-pass" not in line for line in lines)
    tee_text = (tmp_path / "tee.log").read_text(encoding="utf-8")
    assert "http_port 3128" in tee_text


def test_running_proxy_retries_auth_without_truncating_the_password_file(tmp_path: Path) -> None:
    apply_password = "/usr/bin/htpasswd -i /etc/squid/passwd demo-user"
    result, lines = _run(tmp_path, "-proxy", running_proxy=True, fail=apply_password)

    assert result.returncode != 0
    assert apply_password in lines
    assert all("htpasswd -i -c" not in line for line in lines)
    assert "systemctl reload squid" not in lines
    assert "Installation completed successfully" not in result.stdout


@pytest.mark.parametrize("interactive", [False, True])
def test_proxy_without_credentials_aborts_before_system_changes(tmp_path: Path, interactive: bool) -> None:
    if interactive:
        answers = ["n"] * 8
        answers[1] = answers[7] = "y"  # basic-tools and proxy
        result, lines = _run(tmp_path, stdin="\n".join(answers) + "\n", proxy_credentials=False)
    else:
        result, lines = _run(tmp_path, "-basic-tools", "-proxy", proxy_credentials=False)

    assert result.returncode != 0
    assert "PROXY_USER" in result.stderr and "PROXY_PASS" in result.stderr
    assert lines == []


def test_invalid_ssh_config_is_restored_without_restart(tmp_path: Path) -> None:
    result, lines = _run(tmp_path, "-ssh-security", fail="sshd -t")

    assert result.returncode != 0
    assert "sshd -t" in lines
    assert "systemctl restart ssh" not in lines
    assert "rm -f -- /etc/ssh/sshd_config.d/00-security.conf" in lines


def test_ssh_security_aborts_without_authorized_keys(tmp_path: Path) -> None:
    result, lines = _run(tmp_path, "-ssh-security", authorized_keys=False)

    assert result.returncode != 0
    assert "authorized_keys" in result.stderr
    assert lines == []


def test_help_lists_every_step_without_touching_the_host(tmp_path: Path) -> None:
    result, lines = _run(tmp_path, "--help")

    assert result.returncode == 0, result.stderr
    for step in ("-apt-update", "-fail2ban", "-tailscale", "-proxy-port=PORT"):
        assert step in result.stdout
    assert lines == []


def test_unknown_flags_stop_before_any_step_runs(tmp_path: Path) -> None:
    result, lines = _run(tmp_path, "-apt-update", "-fail2bn", "--coolfy", "fail2ban", "-bogus=1", "-set-password", "-zsh", "-xrdp", "-ssh-port=2222", "-firewall", "-fastfetch")

    assert result.returncode == 2
    assert "Unknown option: -fail2bn (did you mean -fail2ban?)" in result.stderr
    assert "Unknown option: --coolfy (did you mean -coolify?)" in result.stderr
    assert "Unknown option: fail2ban" in result.stderr
    assert "Unknown option: -bogus=1" in result.stderr
    assert "Unknown option: -set-password" in result.stderr
    assert "Unknown option: -zsh" in result.stderr
    assert "Unknown option: -xrdp" in result.stderr
    assert "Unknown option: -ssh-port=2222" in result.stderr
    assert "Unknown option: -firewall" in result.stderr
    assert "Unknown option: -fastfetch" in result.stderr
    assert "Nothing was changed" in result.stderr
    assert lines == []


def test_double_dash_flags_and_proxy_colon_port_are_accepted(tmp_path: Path) -> None:
    result, lines = _run(tmp_path, "--proxy:8080")
    tee_text = (tmp_path / "tee.log").read_text(encoding="utf-8")

    assert result.returncode == 0, result.stderr
    assert "Unknown option" not in result.stderr
    assert "8080" in result.stdout + result.stderr
    assert "http_port 8080" in tee_text
    assert "systemctl restart squid" in lines
    assert "systemctl reload squid" not in lines


def test_coolify_runs_installer_with_root_home(tmp_path: Path) -> None:
    env, log = _stub_env(tmp_path)
    _write_executable(tmp_path / "bin" / "tailscale", "exit 0")

    result = subprocess.run(
        ["/opt/homebrew/bin/bash" if Path("/opt/homebrew/bin/bash").exists() else "bash",
         str(SETUP), "-coolify", "-tailscale"],
        text=True,
        capture_output=True,
        cwd=tmp_path,
        env=env,
        check=False,
    )
    lines = log.read_text(encoding="utf-8").splitlines() if log.exists() else []

    assert result.returncode == 0, result.stderr
    assert any(line.startswith("-H bash ") for line in lines)


def test_fail2ban_installs_systemd_backend(tmp_path: Path) -> None:
    env, log = _stub_env(tmp_path)
    _write_executable(tmp_path / "bin" / "fail2ban-client", "exit 0")

    result = subprocess.run(
        ["/opt/homebrew/bin/bash" if Path("/opt/homebrew/bin/bash").exists() else "bash",
         str(SETUP), "-fail2ban"],
        text=True,
        capture_output=True,
        cwd=tmp_path,
        env=env,
        check=False,
    )
    lines = log.read_text(encoding="utf-8").splitlines() if log.exists() else []
    tee_text = (tmp_path / "tee.log").read_text(encoding="utf-8")

    assert result.returncode == 0, result.stderr
    assert "DEBIAN_FRONTEND=noninteractive NEEDRESTART_MODE=a apt install -y fail2ban python3-systemd" in lines
    assert "tee /etc/fail2ban/jail.d/00-systemd.local" in lines
    assert "systemctl restart fail2ban" in lines
    assert "backend = systemd" in tee_text


def test_ssh_security_disables_kbd_interactive_and_honors_running_coolify(tmp_path: Path) -> None:
    result, lines = _run(tmp_path, "-ssh-security", running_coolify=True)
    tee_text = (tmp_path / "tee.log").read_text(encoding="utf-8")

    assert result.returncode == 0, result.stderr
    assert "systemctl restart ssh" in lines
    assert "PermitRootLogin prohibit-password" in tee_text
    assert "PasswordAuthentication no" in tee_text
    assert "KbdInteractiveAuthentication no" in tee_text
