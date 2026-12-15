"""The slurm hooks report a failed app as failed, also when the exit-code file is not visible yet.

hooks/slurm/start and hooks/slurm/status run for real; sbatch, smon and scontrol are stubbed. The sbatch stub
runs the generated _main directly and records its exit status, which is what slurm turns into the job state
(0 -> COMPLETED, otherwise FAILED). status return codes: 1 = finished successfully, 2 = failed.
"""
import os
import shutil
import subprocess
from pathlib import Path

import pytest

HOOKS = Path(__file__).resolve().parent.parent / "hooks" / "slurm"

STUBS = {
    "sbatch": "#!/bin/bash\nbash _main >/dev/null 2>&1\necho $? > .job_rc\necho 4242\n",
    "smon": "#!/bin/bash\nsleep 300\n",
    "scontrol": (
        "#!/bin/bash\n"
        'if [ "$(cat .job_rc)" = 0 ]; then state=COMPLETED; else state=FAILED; fi\n'
        'echo "   JobState=$state Reason=None Dependency=(null)"\n'
    ),
}


@pytest.fixture
def env(tmp_path):
    if shutil.which("bash") is None:
        pytest.skip("needs bash")
    bindir = tmp_path / "bin"
    bindir.mkdir()
    for name, body in STUBS.items():
        p = bindir / name
        p.write_text(body)
        p.chmod(0o755)
    e = dict(os.environ)
    e["PATH"] = f"{bindir}:{e['PATH']}"
    return e


def run_task(tmp_path, env, app_exit):
    wd = tmp_path / f"task{app_exit}"
    wd.mkdir()
    main = wd / "main"
    main.write_text(f'#!/bin/bash\n#SBATCH --job-name=t\necho "ERROR: boom" >&2\nexit {app_exit}\n')
    main.chmod(0o755)
    subprocess.run(["bash", str(HOOKS / "start")], cwd=wd, env=env, capture_output=True, check=True)
    status = lambda: subprocess.run(["bash", str(HOOKS / "status")], cwd=wd, env=env, capture_output=True).returncode
    visible = status()
    (wd / "exit-code").rename(wd / "exit-code.hidden")  # not yet visible to the polling node
    hidden = status()
    return {
        "exit_code_file": (wd / "exit-code.hidden").read_text().strip(),
        "job_rc": (wd / ".job_rc").read_text().strip(),
        "status_visible": visible,
        "status_hidden": hidden,
    }


def test_failed_app_is_reported_failed(tmp_path, env):
    r = run_task(tmp_path, env, 1)
    assert r["exit_code_file"] == "1"
    assert r["job_rc"] == "1"  # slurm records FAILED, not COMPLETED
    assert r["status_visible"] == 2
    assert r["status_hidden"] == 2


def test_successful_app_is_reported_finished(tmp_path, env):
    r = run_task(tmp_path, env, 0)
    assert r["exit_code_file"] == "0"
    assert r["job_rc"] == "0"
    assert r["status_visible"] == 1
    assert r["status_hidden"] == 1
