import json
import os
from pathlib import Path
import subprocess
import sys

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
COMPLETIONS = REPO_ROOT / "mac_init" / "completions"


def _zsh(script: str, **env: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["zsh", "-f", "-c", script],
        capture_output=True, text=True, check=False,
        env={**os.environ, "CLOUD_UTILS_ROOT": str(REPO_ROOT), **env},
    )


@pytest.mark.parametrize("path", sorted(COMPLETIONS.iterdir()), ids=lambda p: p.name)
def test_completion_files_are_valid_zsh(path: Path) -> None:
    assert subprocess.run(["zsh", "-n", str(path)], check=False).returncode == 0


def test_dbt_completion_file_matches_the_generated_script() -> None:
    generated = subprocess.run(
        [sys.executable, "-m", "db_tools.cli", "completion", "zsh"],
        capture_output=True, text=True, check=True,
    ).stdout
    # The file is click's script up to its eval-or-autoload switch, then an unconditional call.
    head = generated.split("if [[ $zsh_eval_context")[0]
    current = (COMPLETIONS / "_dbt").read_text(encoding="utf-8")
    assert current.startswith(head), "click's dbt completion changed: regenerate mac_init/completions/_dbt"
    assert current.rstrip().endswith('_dbt_completion "$@"')


def test_load_registers_every_command_after_compinit(tmp_path: Path) -> None:
    result = _zsh(
        f"autoload -Uz compinit; compinit -u -d {tmp_path}/zcompdump; "
        f"source {REPO_ROOT}/mac_init/load.zsh; "
        "for c in bud gt skm dbt 2fa ej; do print -r -- $c=$_comps[$c]; done",
        HOME=str(tmp_path),
    )
    assert result.stdout.split() == [
        "bud=_bud", "gt=_gt", "skm=_skm", "dbt=_dbt", "2fa=_2fa", "ej=_ej",
    ], result.stderr


def test_items_read_names_from_the_config_dir(tmp_path: Path) -> None:
    (tmp_path / "gt").mkdir()
    (tmp_path / "gt" / "backups.json").write_text(json.dumps(
        {"version": 4, "repos": [{"url": "git@host:a/b.git"}, "git@host:c/d.git"]}))
    (tmp_path / "skm").mkdir()
    (tmp_path / "skm" / "sources.json").write_text(json.dumps(
        {"version": 1, "sources": [{"source": "owner/skills", "skills": []}]}))
    (tmp_path / "bud").mkdir()
    (tmp_path / "bud" / "desired.json").write_text(json.dumps(
        {"version": 1, "formulas": ["bat"], "casks": ["zed"], "taps": ["mongodb/brew"]}))

    def items(kind: str) -> list[str]:
        result = _zsh(
            f"fpath=({COMPLETIONS} $fpath); autoload -Uz _cloud_utils_items; _cloud_utils_items {kind}",
            CLOUD_UTILS_CONFIG_DIR=str(tmp_path),
        )
        return result.stdout.splitlines()

    assert items("gt-repos") == ["1:git@host:a/b.git", "2:git@host:c/d.git"]
    assert items("skm-sources") == ["owner/skills:#1"]
    assert items("bud-names") == ["bat:formula", "zed:cask", "mongodb/brew:tap"]
    assert items("bud-casks") == ["zed:cask"]


def test_items_are_empty_when_the_config_is_missing(tmp_path: Path) -> None:
    result = _zsh(
        f"fpath=({COMPLETIONS} $fpath); autoload -Uz _cloud_utils_items; _cloud_utils_items gt-repos",
        CLOUD_UTILS_CONFIG_DIR=str(tmp_path),
    )
    assert result.stdout == ""
