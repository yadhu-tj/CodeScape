"""Execute reviewed local regression files and collect sandbox phase reports."""

from collections import deque
from collections.abc import Callable
import csv
import io
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
from threading import Thread
from uuid import uuid4

if __package__ == "backend.services":
    from ..utils.build_sandbox import hardened_run
else:
    from utils.build_sandbox import hardened_run


REPORT_MARKER = "CODESCAPE_REPORT_JSON"
IMAGE_ID = re.compile(r"sha256:[0-9a-f]{64}\Z")
SANDBOX_TEST = """\
import hashlib, json, os, stat, subprocess, sys
from pathlib import Path

assert os.getuid() == os.getgid() == 1000
command = [
    sys.executable, "-m", "pytest", "-q", "-p", "codescape_pytest_reporter",
    "-c", "/dev/null", "--rootdir=/workspace",
    "-o", "cache_dir=/tmp/.pytest_cache",
]
result = subprocess.run(command + sys.argv[1:], stdout=sys.stderr)
path = Path("/workspace/test_run/pytest-report.json")
try:
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, "rb") as stream:
        if not stat.S_ISREG(os.fstat(stream.fileno()).st_mode):
            sys.exit(125)
        raw = stream.read(2_000_001)
    if len(raw) > 2_000_000 or not isinstance(report := json.loads(raw), dict):
        sys.exit(125)
    report["python_version"] = sys.version.split()[0]
    manifest = Path("/opt/codescape/sandbox-requirements.txt")
    report["dependency_manifest_sha256"] = hashlib.sha256(manifest.read_bytes()).hexdigest()
    print("CODESCAPE_REPORT_JSON", flush=True)
    print(json.dumps(report), flush=True)
except (OSError, ValueError, TypeError):
    sys.exit(125)
sys.exit(result.returncode)
"""


class SandboxSetupError(Exception):
    """The local engine, image, or execution environment is unavailable."""


class SandboxTimeout(Exception):
    """The local sandbox watchdog expired."""

    def __init__(self, seconds: int, container_name: str, output: str):
        super().__init__(f"Sandbox exceeded its {seconds}-second deadline.")
        self.evidence = {"container_name": container_name, "watchdog_seconds": seconds, "output": output}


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


def bind_mount(source: Path, target: str) -> str:
    # Docker's --mount value is CSV. Quote each whole field when necessary.
    output = io.StringIO()
    csv.writer(output, lineterminator="\r\n").writerow(
        ["type=bind", f"source={source}", f"target={target}", "readonly"],
    )
    return output.getvalue().removesuffix("\r\n")


def run_sandbox(
    docker: str, image: str, repo: Path, assets: Path, tests: list[str], timeout: int,
    *, overlay: tuple[Path, str] | None = None,
    import_root: str = ".", on_log: Callable[[str], None] | None = None,
    load_conftest: bool = False,
) -> dict:
    name = "codescape-run-" + uuid4().hex
    command = hardened_run(docker, image, name, repo)
    repo_mount = command.index("--mount") + 1
    command[repo_mount] = bind_mount(repo.resolve(), "/workspace/repo")
    command[1:1] = ["--context", "default"]
    image_index = len(command) - 1
    python_root = "/workspace/repo" + ("/" + import_root if import_root != "." else "")
    options = [
        "--log-driver", "none",
        "--mount", bind_mount(assets, "/workspace/authored"),
        "--env", f"PYTHONPATH=/workspace/authored:{python_root}",
    ]
    if overlay is not None:
        local, relative = overlay
        options += ["--mount", bind_mount(local, f"/workspace/repo/{relative}")]
    command[image_index:image_index] = options
    env = docker_environment()
    pytest_args = tests if load_conftest else ["--noconftest", *tests]
    stdout = bytearray()
    logs = deque(maxlen=160)

    def read_report(stream):
        while chunk := stream.read(64 * 1024):
            if len(stdout) < 2_200_000:
                stdout.extend(chunk)

    def read_logs(stream):
        forwarded = 0
        while chunk := stream.readline(4096):
            line = chunk.decode("utf-8", errors="replace")
            logs.append(line)
            if on_log is not None and forwarded < 100:
                on_log(line.rstrip("\r\n"))
                forwarded += 1

    try:
        with subprocess.Popen(
            command + ["python", "-I", "-c", SANDBOX_TEST, *pytest_args],
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=env,
        ) as process:
            readers = [
                Thread(target=read_report, args=(process.stdout,), daemon=True),
                Thread(target=read_logs, args=(process.stderr,), daemon=True),
            ]
            for reader in readers:
                reader.start()
            try:
                exit_code = process.wait(timeout=timeout)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait()
                raise
            finally:
                for reader in readers:
                    reader.join()
    except subprocess.TimeoutExpired:
        raise SandboxTimeout(timeout, name, "".join(logs)[-24_000:]) from None
    finally:
        try:
            subprocess.run(
                [docker, "--context", "default", "rm", "--force", name],
                capture_output=True, timeout=5, env=env,
            )
        except (OSError, subprocess.TimeoutExpired):
            # The engine can disappear while cleaning up a timed-out run.
            pass
    report_output = stdout.decode("utf-8", errors="replace")
    output, marker, payload = ("\n" + report_output).rpartition("\n" + REPORT_MARKER + "\n")
    details = {
        "container_name": name, "container_exit_code": exit_code,
        "output": "".join(logs)[-24_000:],
        "stderr": output[-4_000:] if marker else report_output[-4_000:],
    }
    if not marker or exit_code > 5 or exit_code < 0 or len(stdout) > 2_200_000:
        return {**details, "infrastructure_error": "The container exited without a complete pytest report."}
    try:
        report = json.loads(payload)
        if (not isinstance(report, dict) or type(report.get("exit_code")) is not int
                or report["exit_code"] != exit_code):
            raise ValueError("Report and host exit codes differ.")
    except ValueError:
        return {**details, "infrastructure_error": "The pytest report is invalid."}
    return {**details, "pytest": report}


def validate_suite(evidence: dict, expected_ids: set[str] | None) -> tuple[str, dict]:
    report = evidence.get("pytest")
    if not isinstance(report, dict):
        raise SandboxSetupError(evidence.get("infrastructure_error", "The pytest report is missing."))
    exit_code = report.get("exit_code")
    if type(exit_code) is not int or exit_code not in (0, 1, 2, 5):
        raise SandboxSetupError("Pytest terminated without a usable test result.")
    collected, phases, errors = (
        report.get("collected"), report.get("phases"), report.get("collection_errors"),
    )
    if not all(isinstance(part, list) for part in (collected, phases, errors)):
        raise SandboxSetupError("The pytest report has an invalid structure.")
    if any(not isinstance(node_id, str) for node_id in collected):
        raise SandboxSetupError("The pytest report has invalid test IDs.")
    if errors and (
        exit_code not in (1, 2)
        or any(not isinstance(error, dict) or not isinstance(error.get("node_id"), str)
               or not isinstance(error.get("message"), str) for error in errors)
    ):
        raise SandboxSetupError("The pytest collection errors do not match the container exit.")
    if errors or (not collected and exit_code == 5):
        return "setup", {}
    if expected_ids is None:
        expected_ids = set(collected)
    if not expected_ids or set(collected) != expected_ids or len(collected) != len(expected_ids):
        raise SandboxSetupError("The collected tests differ from the reviewed suite.")
    by_id = {node_id: {} for node_id in expected_ids}
    for record in phases:
        if not isinstance(record, dict):
            raise SandboxSetupError("A pytest phase record is invalid.")
        node_id, phase, outcome = record.get("node_id"), record.get("phase"), record.get("outcome")
        if (not isinstance(node_id, str) or node_id not in by_id
                or phase not in ("setup", "call", "teardown")
                or outcome not in ("passed", "failed", "skipped") or phase in by_id[node_id]):
            raise SandboxSetupError("The pytest phase records do not match the reviewed suite.")
        earlier = by_id[node_id]
        if (phase == "call" and (list(earlier) != ["setup"] or earlier["setup"]["outcome"] != "passed")
                or phase == "teardown" and "setup" not in earlier
                or phase == "setup" and earlier):
            raise SandboxSetupError("The pytest lifecycle phases are out of order.")
        frames = record.get("frames", [])
        if not isinstance(frames, list) or any(
            not isinstance(frame, dict) or not isinstance(frame.get("path"), str)
            or not isinstance(frame.get("function"), str) or type(frame.get("line")) is not int
            or frame["line"] < 1 for frame in frames
        ):
            raise SandboxSetupError("A pytest traceback record is malformed.")
        earlier[phase] = record
    if any("setup" not in test or "teardown" not in test for test in by_id.values()):
        raise SandboxSetupError("The pytest report is missing lifecycle phases.")
    if any(test[phase]["outcome"] != "passed"
           for test in by_id.values() for phase in ("setup", "teardown")):
        return "setup", {}
    if any("call" not in test for test in by_id.values()):
        raise SandboxSetupError("The pytest report is missing executed tests.")
    calls = {node_id: test["call"] for node_id, test in by_id.items()}
    outcomes = {call["outcome"] for call in calls.values()}
    if outcomes == {"passed"} and exit_code == 0:
        return "passed", calls
    if outcomes <= {"passed", "failed"} and "failed" in outcomes and exit_code == 1:
        return "failed", calls
    if "skipped" in outcomes:
        return "setup", {}
    raise SandboxSetupError("Pytest phase outcomes do not match the container exit.")
