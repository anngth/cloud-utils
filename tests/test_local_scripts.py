"""Exercise the local shell loader and MTProto secret generator in isolation."""

from __future__ import annotations

import os
from pathlib import Path
import re
import shutil
import stat
import subprocess

import pytest

ROOT = Path(__file__).resolve().parents[1]
GENERATOR = ROOT / "mtproto/save_random_hex.sh"
SECRET_KEYS = {"MTPROTO_MTG_SECRET", "MTPROTO_TELEGRAM_SECRET"}


def _generate(cwd: Path, env: dict[str, str] | None = None) -> subprocess.CompletedProcess[str]:
    return subprocess.run(["/bin/bash", str(GENERATOR)], cwd=cwd, env=env, capture_output=True, text=True, check=False)


def _read_secrets(path: Path) -> dict[str, str]:
    secrets = {}
    for line in path.read_text().splitlines():
        name, _, value = line.partition("=")
        if name in SECRET_KEYS:
            if name in secrets or re.fullmatch(r"[0-9a-f]{32}", value) is None:
                pytest.fail(f"Invalid or duplicate assignment for {name}")
            secrets[name] = value
    assert secrets.keys() == SECRET_KEYS
    return secrets


def test_mtproto_creates_private_env_without_disclosing_secrets(tmp_path: Path) -> None:
    result = _generate(tmp_path)

    assert result.returncode == 0
    env_file = tmp_path / ".env"
    secrets = _read_secrets(env_file)
    if any(secret in result.stdout + result.stderr for secret in secrets.values()):
        pytest.fail("The generator printed a secret")
    assert stat.S_IMODE(env_file.stat().st_mode) == 0o600


def test_mtproto_rotates_both_keys_and_preserves_existing_settings(tmp_path: Path) -> None:
    env_file = tmp_path / ".env"
    assert _generate(tmp_path).returncode == 0
    original_secrets = _read_secrets(env_file)
    extra_settings = (
        "# Keep these settings\n"
        "EXTRA='abc = 123 # value'\n"
        "REFERENCE=${MTPROTO_MTG_SECRET}:${MTPROTO_TELEGRAM_SECRET}"
    )
    with env_file.open("a") as file:
        file.write(extra_settings)
    env_file.chmod(0o644)

    assert _generate(tmp_path).returncode == 0

    new_secrets = _read_secrets(env_file)
    if any(new_secrets[key] == original_secrets[key] for key in SECRET_KEYS):
        pytest.fail("The generator left at least one secret unchanged")
    assignments = env_file.read_text()
    if extra_settings not in assignments:
        pytest.fail("The generator changed an unrelated setting")
    reference_offset = assignments.index("REFERENCE=")
    for key in SECRET_KEYS:
        key_offset = assignments.index(f"{key}=")
        assert key_offset < reference_offset
    assert stat.S_IMODE(env_file.stat().st_mode) == 0o600


def test_mtproto_failed_replacement_keeps_original_env(tmp_path: Path) -> None:
    env_file = tmp_path / ".env"
    original = "EXTRA=keep-me\n"
    env_file.write_text(original)
    fake_mv = tmp_path / "mv"
    fake_mv.write_text("#!/bin/sh\nexit 1\n")
    fake_mv.chmod(0o755)
    env = {**os.environ, "PATH": f"{tmp_path}{os.pathsep}{os.environ['PATH']}"}

    exit_code = _generate(tmp_path, env).returncode

    assert exit_code != 0
    assert env_file.read_text() == original
    assert set(tmp_path.iterdir()) == {env_file, fake_mv}


@pytest.mark.parametrize("extended_glob", ["off", "on"])
def test_zsh_loader_loads_functions_without_changing_glob_option(extended_glob: str) -> None:
    zsh = shutil.which("zsh")
    if zsh is None:
        pytest.skip("zsh is unavailable")

    result = subprocess.run(
        [
            zsh, "-f", "-c",
            """
            unset CLOUD_UTILS_ROOT
            if [[ $2 == on ]]; then setopt extended_glob; fi
            source "$1"
            whence -w cdl cdc ej
            print -r -- "extendedglob=${options[extendedglob]}"
            [[ $path[1] == "$CLOUD_UTILS_ROOT/mac_scripts" ]]
            """,
            "zsh", str(ROOT / "mac_init/load.zsh"), extended_glob,
        ],
        capture_output=True,
        text=True,
        check=False,
    )

    assert result.returncode == 0, result.stderr
    assert result.stdout.splitlines() == [
        "cdl: function", "cdc: function", "ej: function", f"extendedglob={extended_glob}",
    ]
