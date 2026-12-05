"""Install and run a packaged Digital Life distribution."""

import argparse
import base64
import hashlib
import json
import os
import platform
import re
import secrets
import shutil
import signal
import socket
import stat
import subprocess
import sys
import tempfile
import time
import venv
import webbrowser
from pathlib import Path
from urllib.error import URLError
from urllib.request import HTTPRedirectHandler, ProxyHandler, Request, build_opener
from zipfile import ZipFile

from update_manager import boot_version
from update_records import read_record, write_record

ROOT = Path(__file__).resolve().parent
CONFIG_ROOT = Path(os.environ.get("DIGITAL_LIFE_CONFIG_DIR", ROOT)).resolve()
UPDATE_DIR = CONFIG_ROOT / "updates"
DESKTOP_RUNTIME = CONFIG_ROOT / "desktop" / "runtime"
VENV = ROOT / ".venv"
EXECUTABLES = VENV / ("Scripts" if os.name == "nt" else "bin")
BUNDLED_PYTHON = ROOT / "runtime" / "python" / "python.exe"
PORTABLE = os.name == "nt" and BUNDLED_PYTHON.is_file()
PYTHON = (
    BUNDLED_PYTHON if PORTABLE else EXECUTABLES / ("python.exe" if os.name == "nt" else "python")
)
ENV_KEY = re.compile(r"DL_[A-Z0-9_]+")
CHARACTER = "/v1/characters/test-roommate"
PLUGINS = {
    "builtin.desktop-pet": ("desktop", "DL_DESKTOP_PET_TOKEN"),
    "builtin.life-wallpaper": ("wallpaper", "DL_LIFE_WALLPAPER_TOKEN"),
}
DESKTOP_TOKENS = tuple(token for _, token in PLUGINS.values())
DESKTOP_SYSTEM_ENV = set(
    """
    PATH HOME USER LOGNAME SHELL TMPDIR TMP TEMP LANG LANGUAGE
    SYSTEMROOT SYSTEMDRIVE WINDIR COMSPEC PATHEXT USERNAME USERPROFILE
    APPDATA LOCALAPPDATA PROGRAMDATA ALLUSERSPROFILE HOMEDRIVE HOMEPATH
    USERDOMAIN OS PROCESSOR_ARCHITECTURE NUMBER_OF_PROCESSORS
    PROGRAMFILES PROGRAMFILES(X86) PROGRAMW6432 COMMONPROGRAMFILES COMMONPROGRAMFILES(X86)
    DISPLAY XAUTHORITY WAYLAND_DISPLAY DBUS_SESSION_BUS_ADDRESS
    XDG_RUNTIME_DIR XDG_CONFIG_HOME XDG_CACHE_HOME XDG_DATA_HOME XDG_DATA_DIRS
    XDG_SESSION_TYPE XDG_CURRENT_DESKTOP __CF_USER_TEXT_ENCODING
""".split()
)


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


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
    config_file = CONFIG_ROOT / ".env"
    seen: set[str] = set()
    lines = (
        config_file.read_text(encoding="utf-8-sig").splitlines() if config_file.is_file() else []
    )
    for number, raw in enumerate(lines, 1):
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
    cached_tokens = CONFIG_ROOT / ".env.desktop.json"
    if cached_tokens.is_file():
        stored = json.loads(cached_tokens.read_text(encoding="utf-8"))
        for key in DESKTOP_TOKENS:
            if not result.get(key) and key in stored:
                result[key] = stored[key]
    return result


def configure(database_url: str | None) -> None:
    if database_url is not None and any(char in database_url for char in "\r\n\0"):
        raise SystemExit("Database URL must be a single line.")
    fixture_tokens = {
        key: secrets.token_urlsafe(36)
        for key in (
            "DL_FIXTURE_OWNER_TOKEN",
            "DL_FIXTURE_READER_TOKEN",
            "DL_FIXTURE_CHANNEL_TOKEN",
            *DESKTOP_TOKENS,
        )
    }
    fixture_tokens["DL_CURSOR_KEY"] = base64.urlsafe_b64encode(secrets.token_bytes(32)).decode(
        "ascii"
    )
    if PORTABLE:
        fixture_tokens["DL_FIXTURE_DESKTOP_TOKEN"] = secrets.token_urlsafe(36)
        fixture_tokens["DL_SIMULATED_SOCIAL"] = "1"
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
        descriptor = os.open(CONFIG_ROOT / ".env", os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    except FileExistsError:
        raise SystemExit(".env already exists; edit the existing file or use it as is.") from None
    with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
        handle.write("\n".join(lines) + "\n")
    print("Created .env with local fixture credentials.")


def run(*args: str, env: dict[str, str] | None = None, cwd: Path = ROOT) -> None:
    try:
        subprocess.run(
            args,
            cwd=cwd,
            env=env,
            check=True,
            **(
                {
                    "creationflags": subprocess.CREATE_NO_WINDOW,
                    "stdout": sys.stdout,
                    "stderr": sys.stderr,
                }
                if PORTABLE
                else {}
            ),
        )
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


def desktop_environment() -> dict[str, str]:
    environment = read_environment()
    if environment.get("DL_LIFE_ENABLED", "1") != "1" or all(
        environment.get(key) for key in DESKTOP_TOKENS
    ):
        return environment
    # 旧包没有自动配置两条展示令牌。补齐缺项，沿用现有配置和其他凭证。
    tokens = {key: secrets.token_urlsafe(36) for key in DESKTOP_TOKENS if not environment.get(key)}
    cache = CONFIG_ROOT / ".env.desktop.json"
    if cache.is_file():
        tokens = {**json.loads(cache.read_text(encoding="utf-8")), **tokens}
    with tempfile.NamedTemporaryFile(
        mode="w", encoding="utf-8", dir=CONFIG_ROOT, delete=False
    ) as output:
        temp = Path(output.name)
        json.dump(tokens, output)
    try:
        temp.replace(cache)
    finally:
        temp.unlink(missing_ok=True)
    return read_environment()


def entrypoint(name: str) -> list[str]:
    if PORTABLE:
        return [str(PYTHON), "-m", f"digital_life.entrypoints.{name}"]
    extension = ".exe" if os.name == "nt" else ""
    entry = EXECUTABLES / f"digital-life-{name}{extension}"
    if not entry.is_file():
        raise SystemExit("Digital Life is not installed. Run install again.")
    return [str(entry)]


def migrate(environment: dict[str, str]) -> None:
    run(str(PYTHON), "-m", "alembic", "-c", "alembic.ini", "upgrade", "head", env=environment)


def spawn(
    args: list[str], environment: dict[str, str], *, stop_via_pipe: bool = False
) -> subprocess.Popen:
    flags = subprocess.CREATE_NEW_PROCESS_GROUP if os.name == "nt" else 0
    if PORTABLE and Path(args[0]).name.lower() in {"python.exe", "pythonw.exe"}:
        flags |= subprocess.CREATE_NO_WINDOW
    return subprocess.Popen(
        args,
        cwd=CONFIG_ROOT,
        env=environment,
        stdin=subprocess.PIPE if stop_via_pipe else subprocess.DEVNULL,
        start_new_session=os.name != "nt",
        creationflags=flags,
        **({"stdout": sys.stdout, "stderr": sys.stderr} if PORTABLE else {}),
    )


def finish(process: subprocess.Popen, *, stop_file: Path | None = None) -> None:
    if process.stdin:
        process.stdin.close()
    if process.poll() is not None:
        return
    if stop_file is not None:
        try:
            stop_file.touch()
        except OSError:
            print("Could not send the desktop shutdown request.", file=sys.stderr, flush=True)
            process.terminate()
            stop_file = None
    elif not process.stdin:
        process.terminate()
    try:
        process.wait(timeout=35 if process.stdin or stop_file is not None else 8)
    except subprocess.TimeoutExpired:
        print("Process did not exit within the shutdown window.", file=sys.stderr, flush=True)
        process.kill()
        process.wait(timeout=5)


def sync_payload(surface: str, installed: bool, version: str) -> Path:
    desktop_dir = ROOT / "desktop"
    target = CONFIG_ROOT / "desktop" / "installed" / surface
    stamp = target / "release-version"
    if installed and stamp.is_file() and stamp.read_text(encoding="ascii") == version:
        return target
    if target.exists():
        shutil.rmtree(target)
    if installed:
        target.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(prefix=f".{surface}-", dir=target.parent) as temporary:
            stage = Path(temporary) / "plugin"
            with ZipFile(desktop_dir / "bundled" / f"{surface}.zip") as archive:
                archive.extractall(stage)
            (stage / stamp.name).write_text(version, encoding="ascii")
            stage.replace(target)
    return target


def sync_desktop(
    info: dict,
    listing: dict,
    environment: dict[str, str],
    origin: str,
    headless: bool,
    running: dict[str, subprocess.Popen],
    started_revisions: dict[str, tuple[int, int]],
) -> None:
    for plugin in listing["plugins"]:
        surface, token = PLUGINS[plugin["manifest"]["plugin_id"]]
        lifecycle_file = DESKTOP_RUNTIME / f"{surface}.json"
        stop_file = DESKTOP_RUNTIME / f"{surface}.stop"
        allowed = (
            not headless
            and listing["desktop"]["enabled"]
            and plugin["enabled"]
            and plugin["installed"]
        )
        revisions = (listing["desktop"]["connection_revision"], plugin["connection_revision"])
        stopped_reading = False
        process = running.get(surface)
        if (
            allowed
            and process is not None
            and process.poll() is None
            and started_revisions.get(surface) != revisions
        ):
            try:
                stopped_reading = read_record(lifecycle_file).get("state") == "denied"
            except ValueError:
                pass
        # 停止时走 Electron 正常退出，先恢复系统壁纸再删除其安装文件。
        # 快速关开时可能错过关闭状态。只有新修订且旧连接已停止读取才重启。
        if (not allowed or stopped_reading) and surface in running:
            stopped = running.pop(surface)
            started_revisions.pop(surface, None)
            finish(stopped, stop_file=stop_file)
            print(f"Desktop plugin stopped: {surface}", flush=True)
        location = sync_payload(surface, plugin["installed"], info["version"])
        if not allowed:
            continue
        if surface in running:
            code = running[surface].poll()
            if code is not None:
                try:
                    lifecycle = read_record(lifecycle_file)
                except ValueError:
                    lifecycle = {}
                if lifecycle.get("state") != "exited":
                    write_record(
                        lifecycle_file,
                        {
                            **lifecycle,
                            "last_state": lifecycle.get("state"),
                            "state": "exited",
                            "exit_code": code,
                        },
                    )
                    print(f"Desktop plugin exited: {surface} ({code})", flush=True)
            continue
        desktop_env = {
            key: value
            for key, value in environment.items()
            if key.upper() in DESKTOP_SYSTEM_ENV or key.startswith("LC_")
        }
        launch_id = secrets.token_hex(16)
        desktop_env.update(
            {
                token: environment[token],
                "DL_DESKTOP_URL": origin,
                "DL_DESKTOP_SURFACE": surface,
                "DL_DESKTOP_PLUGIN_DIR": str(location),
                "DL_DESKTOP_LIFECYCLE_FILE": str(lifecycle_file),
                "DL_DESKTOP_LAUNCH_ID": launch_id,
                "DL_DESKTOP_STOP_FILE": str(stop_file),
                "DL_DESKTOP_SUPERVISOR_PID": str(os.getpid()),
            }
        )
        if PORTABLE and environment.get("DL_LOCAL_CONSOLE_DIR"):
            desktop_env["DL_LOCAL_CONSOLE_DIR"] = environment["DL_LOCAL_CONSOLE_DIR"]
            desktop_env["DL_DESKTOP_PROFILE"] = str(DESKTOP_RUNTIME / f"{surface}-profile")
            desktop_env["DOTNET_BUNDLE_EXTRACT_BASE_DIR"] = str(DESKTOP_RUNTIME / "native")
        if surface == "desktop" and environment.get("DL_FIXTURE_DESKTOP_TOKEN"):
            desktop_env["DL_FIXTURE_DESKTOP_TOKEN"] = environment["DL_FIXTURE_DESKTOP_TOKEN"]
        # 桌面进程只收到自己需要的令牌。用户从托盘退出后，本次运行不自动重开。
        stop_file.unlink(missing_ok=True)
        write_record(lifecycle_file, {"state": "starting", "launch_id": launch_id})
        running[surface] = spawn([str(ROOT / info["desktop"]["executable"])], desktop_env)
        started_revisions[surface] = revisions


def reuse_linux_sandbox() -> None:
    if not sys.platform.startswith("linux") or CONFIG_ROOT == ROOT:
        return
    previous = CONFIG_ROOT / "desktop" / "chrome-sandbox"
    candidate = ROOT / "desktop" / "chrome-sandbox"
    if not previous.is_file() or not candidate.is_file() or candidate.is_symlink():
        return
    mode = previous.stat()
    # 原安装已经配置系统沙箱时，更新可继续使用字节一致的同一个宿主。
    if (
        mode.st_uid == 0
        and mode.st_mode & stat.S_ISUID
        and previous.read_bytes() == candidate.read_bytes()
    ):
        link = candidate.with_name(".configured-chrome-sandbox")
        link.unlink(missing_ok=True)
        link.symlink_to(previous)
        link.replace(candidate)


def start(
    info: dict,
    *,
    headless: bool,
    channel_config: str | None,
    console_ready=None,
    open_browser=None,
    stop_requested=None,
) -> None:
    environment = desktop_environment()
    # 运行器由 API 管理，角色停止或再次启动都只改变角色进程。
    environment.update(
        DL_UPDATE_DIR=str(UPDATE_DIR), DL_RELEASE_VERSION=info["version"], DL_BOOT_LOCAL_WORKER="1"
    )
    environment.setdefault("DL_WORKSPACE_DIR", str(CONFIG_ROOT / "workspace"))
    if channel_config:
        environment.pop("DL_MANAGED_CHANNEL_DIR", None)
    else:
        environment.setdefault("DL_MANAGED_CHANNEL_DIR", str(CONFIG_ROOT / "channels"))
    port = int(environment.get("DL_PORT", "8765"))
    owner = environment.get("DL_FIXTURE_OWNER_TOKEN")
    if not owner:
        raise SystemExit("Initialize .env or set DL_FIXTURE_OWNER_TOKEN before starting.")
    # Windows 上连接不存在的端口可能超时，直接检查本地监听地址能否绑定。
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
        if os.name != "nt":
            probe.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            probe.bind(("127.0.0.1", port))
        except OSError as error:
            raise SystemExit(
                f"Cannot bind API port {port}. Stop the previous API or choose DL_PORT."
            ) from error
    if not headless:
        try:
            reuse_linux_sandbox()
        except OSError:
            print("Could not reuse the configured Linux sandbox.", file=sys.stderr, flush=True)
    migrate(environment)
    seed_flags = (
        ("--desktop-defaults", "--start-local-life") if PORTABLE else ("--desktop-defaults",)
    )
    run(*entrypoint("seed"), *seed_flags, env=environment, cwd=CONFIG_ROOT)
    origin = f"http://127.0.0.1:{port}"
    url = origin + CHARACTER
    browser = build_opener(ProxyHandler({}), NoRedirect())

    def get(path: str) -> dict:
        request = Request(url + path, headers={"Authorization": f"Bearer {owner}"})
        with browser.open(request, timeout=2) as reply:
            return json.load(reply)

    services = {}
    desktop_processes = {}
    desktop_revisions = {}
    updater = None
    console_host = None
    local_console = environment.get("DL_LOCAL_CONSOLE_DIR") if PORTABLE else None
    try:
        services["api"] = spawn(entrypoint("api"), environment)
        until = time.monotonic() + 30
        while True:
            status = services["api"].poll()
            if status is not None:
                raise SystemExit(f"The API process exited during startup with code {status}.")
            try:
                get("/state")
                break
            except (URLError, TimeoutError):
                if time.monotonic() > until:
                    raise SystemExit("The local API did not finish startup.") from None
                time.sleep(0.2)
        if channel_config:
            services["channel"] = spawn(
                [*entrypoint("channel"), "--config", channel_config], environment
            )
        # 新版本通过迁移和本地 API 启动后才记为当前版本。配置始终留在原安装目录。
        write_record(UPDATE_DIR / "active.json", {"version": info["version"]})
        updater = spawn(
            [
                str(PYTHON) if PORTABLE else sys.executable,
                str(ROOT / "update_manager.py"),
                str(UPDATE_DIR),
                str(ROOT / "release.json"),
            ],
            os.environ.copy(),
            stop_via_pipe=True,
        )
        print(f"Digital Life console: {origin}/console", flush=True)
        if console_ready is not None and local_console:
            console_env = {
                key: value
                for key, value in environment.items()
                if key.upper() in DESKTOP_SYSTEM_ENV or key.startswith("LC_")
            }
            console_env.update(
                DL_DESKTOP_SURFACE="console",
                DL_DESKTOP_URL=origin,
                DL_DESKTOP_SUPERVISOR_PID=str(os.getpid()),
                DL_LOCAL_CONSOLE_DIR=local_console,
                DL_PORTABLE_ENTRY_EXE=environment.get("DL_PORTABLE_ENTRY_EXE", ""),
            )
            console_host = spawn([str(ROOT / info["desktop"]["executable"])], console_env)
            console_ready(origin)
        elif not headless:
            try:
                webbrowser.open(f"{origin}/console")
            except (OSError, webbrowser.Error):
                pass  # 无本机默认浏览器时，仍可通过已输出的地址打开控制台。
        previous_error = None
        while True:
            if local_console:
                directory = Path(local_console)
                if (directory / "exit").is_file() or (stop_requested and stop_requested()):
                    return
                try:
                    (directory / "open").unlink()
                except FileNotFoundError:
                    pass
                else:
                    if console_ready is not None:
                        if console_host is None or console_host.poll() is not None:
                            (directory / "window.stop").unlink(missing_ok=True)
                            console_host = spawn(
                                [str(ROOT / info["desktop"]["executable"])], console_env
                            )
                        console_ready(origin)
                try:
                    (directory / "open-browser").unlink()
                except FileNotFoundError:
                    pass
                else:
                    if open_browser is not None:
                        open_browser(origin)
            channel = services.get("channel")
            if channel and channel.poll() is not None:
                print(
                    f"Connector stopped with code {channel.returncode}; core is still running.",
                    file=sys.stderr,
                    flush=True,
                )
                del services["channel"]
            for name, process in services.items():
                if process.poll() is not None:
                    raise SystemExit(f"Service {name} exited with code {process.returncode}.")
            if environment.get("DL_LIFE_ENABLED", "1") == "1":
                try:
                    listing = get("/presentation-plugins")
                    sync_desktop(
                        info,
                        listing,
                        environment,
                        origin,
                        headless,
                        desktop_processes,
                        desktop_revisions,
                    )
                    previous_error = None
                except (URLError, TimeoutError, OSError) as error:
                    if str(error) != previous_error:
                        print(
                            f"Desktop plugin synchronization will retry: {error}",
                            file=sys.stderr,
                            flush=True,
                        )
                        previous_error = str(error)
            time.sleep(1)
    finally:
        if console_host is not None:
            finish(console_host, stop_file=Path(local_console) / "window.stop")
        for surface, process in desktop_processes.items():
            finish(process, stop_file=DESKTOP_RUNTIME / f"{surface}.stop")
        children = [*services.values(), *([updater] if updater is not None else [])]
        for process in reversed(children):
            finish(process)


def interrupt(_number, _frame) -> None:
    raise KeyboardInterrupt


def forward_release(candidate: Path) -> None:
    print(f"Launching {candidate.name}.", flush=True)
    args = [sys.executable, str(candidate / "launcher.py"), *sys.argv[1:]]
    environment = {**os.environ, "DIGITAL_LIFE_CONFIG_DIR": str(CONFIG_ROOT)}
    if os.name != "nt":
        os.execve(sys.executable, args, environment)
    # Windows 的外层启动器等待新进程完成关停，避免中断壁纸还原。
    with subprocess.Popen(args, cwd=CONFIG_ROOT, env=environment) as process:
        try:
            raise SystemExit(process.wait())
        except KeyboardInterrupt:
            raise SystemExit(process.wait(timeout=85)) from None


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
    combined = actions.add_parser("start", help="start core and enabled desktop plugins together")
    combined.add_argument("--headless", action="store_true", help="skip the GUI for this run")
    combined.add_argument(
        "--channel-config", help="also start configured Telegram and OneBot connectors"
    )
    channel = actions.add_parser("channel", help="start or check Telegram and OneBot connectors")
    channel.add_argument("--config", required=True)
    channel.add_argument("--host", default="127.0.0.1")
    channel.add_argument("--port", default=8090, type=int)
    channel.add_argument("--check", action="store_true")
    args = parser.parse_args(sys.argv[1:] or ["start"])
    info = verify_target()
    if args.action not in {"install", "init"}:
        candidate = boot_version(UPDATE_DIR, info, starting=args.action == "start")
        if candidate:
            forward_release(candidate)
    if args.action == "install":
        install(info)
        return
    if args.action == "init":
        configure(args.database_url)
        return
    if not PYTHON.is_file():
        raise SystemExit("Run install before starting Digital Life.")
    if args.action == "migrate":
        migrate(read_environment())
        return
    if args.action == "seed":
        run(*entrypoint("seed"), "--desktop-defaults", env=desktop_environment(), cwd=CONFIG_ROOT)
        return
    if args.action == "start":
        signal.signal(signal.SIGTERM, interrupt)
        try:
            start(info, headless=args.headless, channel_config=args.channel_config)
        except KeyboardInterrupt:
            raise SystemExit(130) from None
        return

    arguments = entrypoint(args.action)
    if args.action == "channel":
        arguments.extend(["--config", args.config, "--host", args.host, "--port", str(args.port)])
        if args.check:
            arguments.append("--check")
    run(*arguments, env=read_environment(), cwd=CONFIG_ROOT)


if __name__ == "__main__":
    main()
