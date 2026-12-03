from __future__ import annotations

from pathlib import Path
import shutil
import subprocess

import pytest

TRANSFER_DIR = Path(__file__).resolve().parents[1] / "rclone"
PROXY_URL = "http://test-user:test-password@proxy.example.invalid:3128"


@pytest.fixture(params=["sh", "ps1"])
def transfer(request: pytest.FixtureRequest, tmp_path: Path) -> tuple[list[str | Path], Path]:
    suffix = request.param
    if suffix == "sh":
        return ["/bin/bash", TRANSFER_DIR / "transfer.sh"], tmp_path

    pwsh = shutil.which("pwsh")
    if pwsh is None:
        pytest.skip("PowerShell is unavailable")
    script = tmp_path / "transfer.ps1"
    # Shadow the connectivity probe so the script cannot reach an external service.
    source = (TRANSFER_DIR / "transfer.ps1").read_text(encoding="utf-8")
    script.write_text(f"function Invoke-WebRequest {{}}\n{source}", encoding="utf-8")
    return [pwsh, "-NoLogo", "-NoProfile", "-NonInteractive", "-File", script], tmp_path


def _run_transfer(
    transfer: tuple[list[str | Path], Path], rclone_status: int | None, proxy_url: str = ""
) -> tuple[subprocess.CompletedProcess[str], list[str]]:
    command, tmp_path = transfer
    fake_bin = tmp_path / "bin"
    fake_bin.mkdir()
    curl = fake_bin / "curl"
    curl.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
    curl.chmod(0o755)
    if rclone_status is not None:
        rclone = fake_bin / "rclone"
        rclone.write_text(
            f"""#!/bin/sh
printf '%s\\n' "$1" "$2" "$3" "$HTTPS_PROXY" >> "$RCLONE_TEST_LOG"
exit {rclone_status}
""",
            encoding="utf-8",
        )
        rclone.chmod(0o755)

    log = tmp_path / "rclone.log"
    result = subprocess.run(
        command,
        env={"PATH": str(fake_bin), "PROXY_URL": proxy_url, "RCLONE_TEST_LOG": str(log)},
        cwd=tmp_path,
        capture_output=True,
        text=True,
        check=False,
        timeout=10,
    )
    calls = log.read_text(encoding="utf-8").splitlines() if log.exists() else []
    return result, calls


def test_proxy_credentials_are_passed_without_being_reported(transfer: tuple[list[str | Path], Path]) -> None:
    result, calls = _run_transfer(transfer, rclone_status=0, proxy_url=PROXY_URL)

    assert result.returncode == 0, result.stderr
    assert "TRANSFER COMPLETED" in result.stdout
    assert PROXY_URL in calls
    assert "test-password" not in result.stdout + result.stderr


def test_transfer_stops_at_the_first_failed_copy(transfer: tuple[list[str | Path], Path]) -> None:
    result, calls = _run_transfer(transfer, rclone_status=7)

    assert result.returncode == 7, result.stdout + result.stderr
    assert "TRANSFER COMPLETED" not in result.stdout
    assert len(calls) == 4
    assert calls[0] == "copy"


def test_missing_rclone_reports_failure(transfer: tuple[list[str | Path], Path]) -> None:
    result, calls = _run_transfer(transfer, rclone_status=None)

    assert result.returncode == 127, result.stdout + result.stderr
    assert "rclone" in result.stderr.lower()
    assert "TRANSFER COMPLETED" not in result.stdout
    assert calls == []
