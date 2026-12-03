import json
import os
from pathlib import Path
import shutil
import stat
import subprocess

REPO_ROOT = Path(__file__).resolve().parents[2]


def _copy_wrapper(tmp_path: Path, name: str) -> Path:
    """Lay out a fake repo like the real one: mac_scripts/<name> -> functions/launch."""
    functions_dir = tmp_path / "repo" / "mac_scripts" / "functions"
    functions_dir.mkdir(parents=True, exist_ok=True)
    launcher = functions_dir / "launch"
    if not launcher.exists():
        shutil.copy2(REPO_ROOT / "mac_scripts" / "functions" / "launch", launcher)
    wrapper = functions_dir.parent / name
    wrapper.symlink_to("functions/launch")
    return wrapper


def _recording_python(
    repo_root: Path,
    exit_code: int,
    *,
    invocation_variable: str = "BUD_INVOCATION",
) -> Path:
    python = repo_root / ".venv" / "bin" / "python"
    python.parent.mkdir(parents=True)
    python.write_text(
        "#!/usr/bin/env python3\n"
        "import json\n"
        "import os\n"
        "import sys\n"
        "from pathlib import Path\n"
        f"Path(os.environ[{invocation_variable!r}]).write_text(\n"
        "    json.dumps(sys.argv[1:])\n"
        ")\n"
        f"raise SystemExit({exit_code})\n",
        encoding="utf-8",
    )
    python.chmod(python.stat().st_mode | stat.S_IXUSR)
    return python


def test_bud_uses_project_venv_and_forwards_arguments(tmp_path: Path) -> None:
    wrapper = _copy_wrapper(tmp_path, "bud")
    repo_root = wrapper.parents[1]
    _recording_python(repo_root, exit_code=37)
    invocation_path = tmp_path / "invocation.json"

    result = subprocess.run(
        [str(wrapper), "list", "--sample"],
        env={"BUD_INVOCATION": str(invocation_path)},
        text=True,
        capture_output=True,
        check=False,
    )

    invocation = json.loads(invocation_path.read_text(encoding="utf-8"))
    assert invocation[:2] == ["-m", "shared.launch"]
    assert invocation[2].endswith("functions/brew-desired-update")
    assert invocation[3:] == ["list", "--sample"]
    assert result.returncode == 37


def test_bud_reports_how_to_create_missing_project_environment(tmp_path: Path) -> None:
    wrapper = _copy_wrapper(tmp_path, "bud")

    result = subprocess.run(
        [str(wrapper)],
        text=True,
        capture_output=True,
        check=False,
    )

    assert result.returncode != 0
    assert result.stdout == ""
    assert "bud" in result.stderr
    assert "uv sync --locked" in result.stderr


def test_twofa_uses_project_venv_and_forwards_arguments_from_foreign_cwd(
    tmp_path: Path,
) -> None:
    wrapper = _copy_wrapper(tmp_path, "2fa")
    repo_root = wrapper.parents[1]
    _recording_python(
        repo_root,
        exit_code=37,
        invocation_variable="TWOFA_INVOCATION",
    )
    invocation_path = tmp_path / "invocation.json"
    foreign_cwd = tmp_path / "foreign"
    foreign_cwd.mkdir()

    result = subprocess.run(
        [str(wrapper), "--help"],
        cwd=foreign_cwd,
        env={"TWOFA_INVOCATION": str(invocation_path)},
        text=True,
        capture_output=True,
        check=False,
    )

    assert invocation_path.exists(), "2fa did not use the project Python"
    invocation = json.loads(invocation_path.read_text(encoding="utf-8"))
    assert invocation == ["-m", "shared.launch", "twofa.cli", "--help"]
    assert result.returncode == 37


def test_twofa_reports_how_to_create_missing_project_environment(
    tmp_path: Path,
) -> None:
    wrapper = _copy_wrapper(tmp_path, "2fa")

    result = subprocess.run(
        [str(wrapper)],
        text=True,
        capture_output=True,
        check=False,
    )

    assert result.returncode != 0
    assert result.stdout == ""
    stderr_lines = result.stderr.splitlines()
    assert len(stderr_lines) == 1
    assert "2fa" in stderr_lines[0]
    assert "uv sync --locked" in stderr_lines[0]
    assert not (wrapper.parents[1] / ".venv").exists()


def test_gt_uses_project_venv_and_forwards_arguments_from_foreign_cwd(
    tmp_path: Path,
) -> None:
    wrapper = _copy_wrapper(tmp_path, "gt")
    repo_root = wrapper.parents[1]
    _recording_python(
        repo_root,
        exit_code=37,
        invocation_variable="GT_INVOCATION",
    )
    invocation_path = tmp_path / "invocation.json"
    foreign_cwd = tmp_path / "foreign"
    foreign_cwd.mkdir()

    result = subprocess.run(
        [str(wrapper), "backup", "--all", "--dry-run"],
        cwd=foreign_cwd,
        env={"GT_INVOCATION": str(invocation_path)},
        text=True,
        capture_output=True,
        check=False,
    )

    assert invocation_path.exists(), "gt did not use the project Python"
    invocation = json.loads(invocation_path.read_text(encoding="utf-8"))
    assert invocation == ["-m", "shared.launch", "git_tools.cli", "backup", "--all", "--dry-run"]
    assert result.returncode == 37


def test_gt_reports_how_to_create_missing_project_environment(
    tmp_path: Path,
) -> None:
    wrapper = _copy_wrapper(tmp_path, "gt")

    result = subprocess.run(
        [str(wrapper)],
        text=True,
        capture_output=True,
        check=False,
    )

    assert result.returncode != 0
    assert result.stdout == ""
    stderr_lines = result.stderr.splitlines()
    assert len(stderr_lines) == 1
    assert "gt" in stderr_lines[0]
    assert "uv sync --locked" in stderr_lines[0]
    assert not (wrapper.parents[1] / ".venv").exists()


def test_dbt_uses_project_venv_and_forwards_arguments_from_foreign_cwd(
    tmp_path: Path,
) -> None:
    wrapper = _copy_wrapper(tmp_path, "dbt")
    repo_root = wrapper.parents[1]
    _recording_python(
        repo_root,
        exit_code=37,
        invocation_variable="DBT_INVOCATION",
    )
    invocation_path = tmp_path / "invocation.json"
    foreign_cwd = tmp_path / "foreign"
    foreign_cwd.mkdir()

    result = subprocess.run(
        [str(wrapper), "list", "--status"],
        cwd=foreign_cwd,
        env={"DBT_INVOCATION": str(invocation_path)},
        text=True,
        capture_output=True,
        check=False,
    )

    assert invocation_path.exists(), "dbt did not use the project Python"
    invocation = json.loads(invocation_path.read_text(encoding="utf-8"))
    assert invocation == ["-m", "shared.launch", "db_tools.cli", "list", "--status"]
    assert result.returncode == 37


def test_dbt_reports_how_to_create_missing_project_environment(
    tmp_path: Path,
) -> None:
    wrapper = _copy_wrapper(tmp_path, "dbt")

    result = subprocess.run(
        [str(wrapper)],
        text=True,
        capture_output=True,
        check=False,
    )

    assert result.returncode != 0
    assert result.stdout == ""
    stderr_lines = result.stderr.splitlines()
    assert len(stderr_lines) == 1
    assert "dbt" in stderr_lines[0]
    assert "uv sync --locked" in stderr_lines[0]
    assert not (wrapper.parents[1] / ".venv").exists()


def test_skm_wrapper_uses_local_python_from_foreign_cwd(tmp_path: Path) -> None:
    wrapper = _copy_wrapper(tmp_path, "skm")
    repo_root = wrapper.parents[1]
    _recording_python(
        repo_root,
        exit_code=37,
        invocation_variable="SKM_INVOCATION",
    )
    invocation_path = tmp_path / "invocation.json"
    foreign_cwd = tmp_path / "foreign"
    foreign_cwd.mkdir()

    result = subprocess.run(
        [str(wrapper), "status"],
        cwd=foreign_cwd,
        env={"SKM_INVOCATION": str(invocation_path)},
        text=True,
        capture_output=True,
        check=False,
    )

    invocation = json.loads(invocation_path.read_text(encoding="utf-8"))
    assert invocation == ["-m", "shared.launch", "skills_manager.cli", "status"]
    assert result.returncode == 37


def test_skm_wrapper_missing_environment_does_not_create_config(
    tmp_path: Path,
) -> None:
    wrapper = _copy_wrapper(tmp_path, "skm")
    env = os.environ.copy()
    env["CLOUD_UTILS_CONFIG_DIR"] = str(tmp_path / "config")

    result = subprocess.run(
        [str(wrapper)],
        env=env,
        text=True,
        capture_output=True,
        check=False,
    )

    assert result.returncode != 0
    assert result.stdout == ""
    assert "skm requires the project environment" in result.stderr
    assert "uv sync --locked" in result.stderr
    assert not (tmp_path / "config").exists()
