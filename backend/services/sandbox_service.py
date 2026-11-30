"""Execute reviewed local regression files and collect sandbox phase reports."""

import json
import os
from pathlib import Path
import re
import shutil
import subprocess
from uuid import uuid4

if __package__ == "backend.services":
    from ..utils.build_sandbox import hardened_run
else:
    from utils.build_sandbox import hardened_run


REPORT_MARKER = "CODESCAPE_REPORT_JSON"
IMAGE_ID = re.compile(r"sha256:[0-9a-f]{64}\Z")
SANDBOX_TEST = """\
import json, os, subprocess, sys
from pathlib import Path

assert os.getuid() == os.getgid() == 1000
command = [
    sys.executable, "-m", "pytest", "-q", "-p", "codescape_pytest_reporter",
    "-c", "/dev/null", "--rootdir=/workspace", "--noconftest",
    "-o", "cache_dir=/tmp/.pytest_cache",
]
result = subprocess.run(command + sys.argv[1:])
path = Path("/workspace/test_run/pytest-report.json")
if path.exists():
    report = json.loads(path.read_text(encoding="utf-8"))
    report["python_version"] = sys.version.split()[0]
    print("CODESCAPE_REPORT_JSON", flush=True)
    print(json.dumps(report), flush=True)
sys.exit(result.returncode)
"""


class SandboxSetupError(Exception):
    """The local engine, image, or execution environment is unavailable."""


class SandboxTimeout(Exception):
    """The local sandbox watchdog expired."""


def docker_environment() -> dict[str, str]:
    # Resolve the local Docker endpoint regardless of the caller's active context.
    return {
        key: value for key, value in os.environ.items()
        if key not in {"DOCKER_HOST", "DOCKER_TLS", "DOCKER_TLS_VERIFY", "DOCKER_CERT_PATH", "DOCKER_CONTEXT"}
    }


def sandbox_image(tag: str) -> tuple[str, str]:
    docker = shutil.which("docker")
    if docker is None:
        raise SandboxSetupError("Docker was not found. Run the backend on the host with the prepared image.")
    result = subprocess.run(
        [docker, "--context", "default", "image", "inspect", "--format", "{{.Id}}", "--", tag],
        capture_output=True, text=True, timeout=10, env=docker_environment(),
    )
    image = result.stdout.strip()
    if result.returncode or not IMAGE_ID.fullmatch(image):
        raise SandboxSetupError("The prepared sandbox image is unavailable on the local Docker engine.")
    return docker, image


def run_sandbox(
    docker: str, image: str, repo: Path, assets: Path, tests: list[str], timeout: int,
    *, overlay: tuple[Path, str] | None = None,
) -> dict:
    name = "codescape-ig1-" + uuid4().hex
    command = hardened_run(docker, image, name, repo)
    command[1:1] = ["--context", "default"]
    image_index = len(command) - 1
    options = [
        "--mount", f"type=bind,source={assets},target=/workspace/authored,readonly",
        "--env", "PYTHONPATH=/workspace/repo:/workspace/authored",
    ]
    if overlay is not None:
        local, relative = overlay
        options += ["--mount", f"type=bind,source={local},target=/workspace/repo/{relative},readonly"]
    command[image_index:image_index] = options
    env = docker_environment()
    try:
        execution = subprocess.run(
            command + ["python", "-c", SANDBOX_TEST, *tests],
            capture_output=True, text=True, encoding="utf-8", errors="replace",
            timeout=timeout, env=env,
        )
    except subprocess.TimeoutExpired:
        raise SandboxTimeout(f"Sandbox exceeded its {timeout}-second deadline.") from None
    finally:
        try:
            subprocess.run(
                [docker, "--context", "default", "rm", "--force", name],
                capture_output=True, timeout=5, env=env,
            )
        except (OSError, subprocess.TimeoutExpired):
            # The engine can disappear while cleaning up a timed-out run.
            pass
    output, marker, payload = execution.stdout.rpartition("\n" + REPORT_MARKER + "\n")
    details = {
        "container_name": name, "container_exit_code": execution.returncode,
        "output": (output if marker else execution.stdout)[-24_000:],
        "stderr": execution.stderr[-4_000:],
    }
    if not marker or execution.returncode > 5 or execution.returncode < 0:
        return {**details, "infrastructure_error": "The container exited without a complete pytest report."}
    try:
        report = json.loads(payload)
        if (not isinstance(report, dict) or type(report.get("exit_code")) is not int
                or report["exit_code"] != execution.returncode):
            raise ValueError("Report and host exit codes differ.")
    except ValueError:
        return {**details, "infrastructure_error": "The pytest report is invalid."}
    return {**details, "pytest": report}
