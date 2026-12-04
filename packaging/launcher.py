"""Install and run a packaged Digital Life distribution."""

import argparse
import base64
import hashlib
import json
import os
import platform
import re
import secrets
import subprocess
import sys
import venv
from pathlib import Path

ROOT = Path(__file__).resolve().parent
VENV = ROOT / ".venv"
EXECUTABLES = VENV / ("Scripts" if os.name == "nt" else "bin")
PYTHON = EXECUTABLES / ("python.exe" if os.name == "nt" else "python")
ENV_KEY = re.compile(r"DL_[A-Z0-9_]+")


def verify_target() -> dict:
    if sys.version_info[:2] != (3, 12):
        raise SystemExit("This archive requires Python 3.12.")
    info = json.loads((ROOT / "release.json").read_text(encoding="utf-8"))
    os_name = {"Windows": "windows", "Linux": "linux", "Darwin": "macos"}.get(platform.system())
    machine = platform.machine().lower()
    architecture = {"amd64": "x86_64", "aarch64": "arm64"}.get(machine, machine)
    if info["target"] != f"{os_name}-{architecture}":
        raise SystemExit(f"This archive targets {info['target']}; choose the matching OS and CPU.")
    return info


def read_environment() -> dict[str, str]:
    result = os.environ.copy()
    config_file = ROOT / ".env"
    if not config_file.is_file():
        return result
    seen: set[str] = set()
    for number, raw in enumerate(config_file.read_text(encoding="utf-8-sig").splitlines(), 1):
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        key, separator, value = line.partition("=")
        key, value = key.strip(), value.strip()
        if not separator or not ENV_KEY.fullmatch(key) or key in seen:
            raise SystemExit(f"Invalid or duplicate configuration name on .env line {number}.")
        seen.add(key)
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "'\"":
            value = value[1:-1]
        result.setdefault(key, value)
    return result


def configure(database_url: str | None) -> None:
    if database_url is not None and any(char in database_url for char in "\r\n\0"):
        raise SystemExit("Database URL must be a single line.")
    fixture_tokens = {
        key: secrets.token_urlsafe(36)
        for key in ("DL_FIXTURE_OWNER_TOKEN", "DL_FIXTURE_READER_TOKEN", "DL_FIXTURE_CHANNEL_TOKEN")
    }
    fixture_tokens["DL_CURSOR_KEY"] = base64.urlsafe_b64encode(secrets.token_bytes(32)).decode(
        "ascii"
    )
    template = (ROOT / "config" / ".env.example").read_text(encoding="utf-8")
    lines = []
    for line in template.splitlines():
        key, _, _ = line.partition("=")
        if key.startswith("DL_"):
            line = f"{key}={fixture_tokens[key]}" if key in fixture_tokens else line
            if key == "DL_DATABASE_URL" and database_url is not None:
                line = f"{key}={database_url}"
        lines.append(line)
    try:
        descriptor = os.open(ROOT / ".env", os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    except FileExistsError:
        raise SystemExit(".env already exists; edit the existing file or use it as is.") from None
    with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
        handle.write("\n".join(lines) + "\n")
    print("Created .env with local fixture credentials.")


def run(*args: str, env: dict[str, str] | None = None) -> None:
    try:
        subprocess.run(args, cwd=ROOT, env=env, check=True)
    except KeyboardInterrupt:
        raise SystemExit(130) from None
    except subprocess.CalledProcessError as error:
        raise SystemExit(error.returncode) from None


def install(info: dict) -> None:
    wheel = ROOT / "wheels" / info["wheel"]
    if hashlib.sha256(wheel.read_bytes()).hexdigest() != info["wheel_sha256"]:
        raise SystemExit("Application wheel checksum did not match release.json.")
    if not PYTHON.is_file():
        venv.EnvBuilder(with_pip=True).create(VENV)
    run(
        str(PYTHON),
        "-m",
        "pip",
        "install",
        "--require-hashes",
        "--only-binary=:all:",
        "--find-links",
        "wheels",
        "-r",
        "requirements.lock",
    )
    run(str(PYTHON), "-m", "pip", "install", "--no-deps", "--force-reinstall", str(wheel))
    run(str(PYTHON), "-m", "pip", "check")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    actions = parser.add_subparsers(dest="action", required=True)
    actions.add_parser("install", help="install the application and locked requirements")
    init = actions.add_parser("init", help="create .env with local fixture credentials")
    init.add_argument("--database-url", help="optional PostgreSQL connection URL")
    actions.add_parser("migrate", help="apply the bundled database migrations")
    actions.add_parser("seed", help="initialize the local fixture")
    actions.add_parser("api", help="start the API process")
    actions.add_parser("worker", help="start the independent worker process")
    channel = actions.add_parser("channel", help="start or check Telegram and OneBot connectors")
    channel.add_argument("--config", required=True)
    channel.add_argument("--host", default="127.0.0.1")
    channel.add_argument("--port", default=8090, type=int)
    channel.add_argument("--check", action="store_true")
    args = parser.parse_args()
    info = verify_target()
    if args.action == "install":
        install(info)
        return
    if args.action == "init":
        configure(args.database_url)
        return
    if not PYTHON.is_file():
        raise SystemExit("Run install before starting Digital Life.")
    if args.action == "migrate":
        run(
            str(PYTHON),
            "-m",
            "alembic",
            "-c",
            "alembic.ini",
            "upgrade",
            "head",
            env=read_environment(),
        )
        return

    extension = ".exe" if os.name == "nt" else ""
    entry = EXECUTABLES / f"digital-life-{args.action}{extension}"
    if not entry.is_file():
        raise SystemExit("Digital Life is not installed. Run install again.")
    arguments = [str(entry)]
    if args.action == "channel":
        arguments.extend(["--config", args.config, "--host", args.host, "--port", str(args.port)])
        if args.check:
            arguments.append("--check")
    run(*arguments, env=read_environment())


if __name__ == "__main__":
    main()
