"""Exercise a release archive against an empty, disposable PostgreSQL database."""

import argparse
import hashlib
import json
import os
import signal
import socket
import subprocess
import sys
import tempfile
import time
from contextlib import contextmanager
from pathlib import Path
from urllib.error import URLError
from urllib.request import ProxyHandler, Request, build_opener
from zipfile import ZipFile


def spare_port() -> int:
    with socket.socket() as server:
        server.bind(("127.0.0.1", 0))
        return server.getsockname()[1]


def stop(process: subprocess.Popen) -> None:
    if os.name == "nt":
        # The cmd launcher and its Python children belong to the disposable smoke run.
        subprocess.run(
            ["taskkill", "/PID", str(process.pid), "/T", "/F"],
            check=False,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
    elif process.poll() is None:
        os.killpg(process.pid, signal.SIGTERM)
    try:
        process.wait(timeout=8)
    except subprocess.TimeoutExpired:
        if os.name != "nt":
            os.killpg(process.pid, signal.SIGKILL)
        else:
            process.kill()
        process.wait(timeout=5)


@contextmanager
def start(command: list[str], stage: Path, environment: dict, name: str):
    log_path = stage / f"{name}.log"
    with log_path.open("wb") as log:
        process = subprocess.Popen(
            [*command, name],
            cwd=stage,
            env=environment,
            stdout=log,
            stderr=subprocess.STDOUT,
            start_new_session=os.name != "nt",
        )
        try:
            yield process
        finally:
            stop(process)


def wait_for_state(url: str, token: str, expected: str, process: subprocess.Popen) -> dict:
    deadline = time.monotonic() + 35
    request = Request(url, headers={"Authorization": f"Bearer {token}"})
    opener = build_opener(ProxyHandler({}))
    last_error: str | None = None
    while time.monotonic() < deadline:
        if process.poll() is not None:
            raise RuntimeError(
                f"Process exited with {process.returncode} while waiting for {expected}."
            )
        try:
            with opener.open(request, timeout=2) as reply:
                state = json.load(reply)
            if state["runtime_status"] == expected:
                return state
            last_error = f"runtime_status={state['runtime_status']}"
        except (URLError, TimeoutError) as error:
            last_error = str(error)
        time.sleep(0.25)
    raise RuntimeError(f"Expected runtime_status={expected}. Last observation: {last_error}")


def smoke(archive: Path, database_url: str) -> None:
    expected = archive.with_suffix(".zip.sha256").read_text(encoding="ascii").split()[0]
    if hashlib.sha256(archive.read_bytes()).hexdigest() != expected:
        raise RuntimeError("Archive SHA-256 mismatch.")

    with tempfile.TemporaryDirectory(prefix="Digital Life smoke ") as work:
        root = Path(work)
        with ZipFile(archive) as zipped:
            zipped.extractall(root)
        stage = root / archive.stem
        command = ["cmd.exe", "/d", "/c", "run.cmd"] if os.name == "nt" else ["sh", "./run.sh"]
        port = spare_port()
        environment = {
            **{key: value for key, value in os.environ.items() if not key.startswith("DL_")},
            "DIGITAL_LIFE_PYTHON": sys.executable,
            "DL_PORT": str(port),
            "PYTHONUNBUFFERED": "1",
        }
        for args in (
            ("install",),
            ("init", "--database-url", database_url),
            ("migrate",),
            ("seed",),
        ):
            subprocess.run([*command, *args], cwd=stage, env=environment, check=True)
        check = subprocess.run(
            [*command, "channel", "--config", "config/channel.example.toml", "--check"],
            cwd=stage,
            env=environment,
            capture_output=True,
            text=True,
        )
        if check.returncode != 1 or json.loads(check.stdout) != {"ready": False, "accounts": []}:
            raise RuntimeError("Packaged connector diagnostics did not match the disabled sample.")
        entries = dict(
            line.split("=", 1)
            for line in (stage / ".env").read_text(encoding="utf-8").splitlines()
            if line.startswith("DL_") and "=" in line
        )
        token = entries["DL_FIXTURE_OWNER_TOKEN"]
        url = f"http://127.0.0.1:{port}/v1/characters/test-roommate/state"

        try:
            with start(command, stage, environment, "api") as api:
                offline = wait_for_state(url, token, "offline", api)
                with start(command, stage, environment, "worker") as worker:
                    running = wait_for_state(url, token, "running", worker)
                    if running["sleep"]["cause"] != offline["sleep"]["cause"]:
                        raise RuntimeError("Worker startup changed the character's sleep cause.")
        except RuntimeError:
            for name in ("api", "worker"):
                log = stage / f"{name}.log"
                if log.is_file():
                    print(
                        log.read_text(encoding="utf-8", errors="replace")[-5000:], file=sys.stderr
                    )
            raise
    print(f"{archive.name}: installation, migrations, HTTP API and worker verified")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dist", default=Path("dist/releases"), type=Path)
    args = parser.parse_args()
    url = os.getenv("DL_RELEASE_TEST_DATABASE_URL")
    if not url:
        raise SystemExit(
            "Set DL_RELEASE_TEST_DATABASE_URL to an empty, disposable PostgreSQL database."
        )
    archives = list(args.dist.glob("digital-life-*.zip"))
    if len(archives) != 1:
        raise SystemExit(f"Expected exactly one native release archive in {args.dist}.")
    smoke(archives[0].resolve(), url)


if __name__ == "__main__":
    main()
