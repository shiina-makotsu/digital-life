"""便携 EXE 解包后的入口，负责当前用户的数据库和首次启动。"""

import csv
import ctypes
import os
import secrets
import socket
import subprocess
import sys
import tempfile
import traceback
import webbrowser
from contextlib import ExitStack, redirect_stderr, redirect_stdout
from pathlib import Path

ROOT = Path(__file__).resolve().parent


def postgres_path(path: Path) -> str:
    if str(path).isascii():
        return str(path)
    # Windows 数据库工具的窄字符参数可能受系统代码页影响。保留界面显示的真实路径。
    if not path.exists() and path.parent != path:
        return str(Path(postgres_path(path.parent)) / path.name)
    get_short_path = ctypes.windll.kernel32.GetShortPathNameW
    needed = get_short_path(str(path), None, 0)
    if needed:
        buffer = ctypes.create_unicode_buffer(needed)
        if 0 < get_short_path(str(path), buffer, needed) < needed:
            return buffer.value
    return str(path)


def choose_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as port:
        port.bind(("127.0.0.1", 0))
        return port.getsockname()[1]


def grant_database_access(
    path: Path, sid: str, permissions: str, *, recursive: bool = False
) -> None:
    utility = Path(os.environ["SystemRoot"]) / "System32" / "icacls.exe"
    args = [str(utility), str(path), "/grant", f"*{sid}:{permissions}", "/L", "/Q"]
    if recursive:
        args.append("/T")
    subprocess.run(
        args,
        creationflags=subprocess.CREATE_NO_WINDOW,
        check=True,
        stdout=sys.stdout,
        stderr=sys.stderr,
    )


def current_user_sid() -> str:
    system = Path(os.environ["SystemRoot"]) / "System32"
    current = subprocess.check_output(
        [str(system / "whoami.exe"), "/user", "/fo", "csv", "/nh"],
        creationflags=subprocess.CREATE_NO_WINDOW,
    ).decode("utf-8", errors="replace")
    _, sid = next(csv.reader(current.splitlines(), skipinitialspace=True))
    if not sid.startswith("S-1-") or not all(part.isdecimal() for part in sid[4:].split("-")):
        raise RuntimeError("Windows did not report a valid account SID.")
    return sid


def prepare_database_access(data: Path) -> str:
    # PostgreSQL 会禁用管理员组权限。显式给当前用户 SID 授权，使同一用户降权后仍可读写。
    sid = current_user_sid()
    runtime = ROOT / "runtime" / "postgresql"
    stamp = runtime / "owner-access"
    if not stamp.exists() or stamp.read_text(encoding="ascii") != sid:
        grant_database_access(ROOT, sid, "RX")
        grant_database_access(runtime.parent, sid, "RX")
        grant_database_access(runtime, sid, "(OI)(CI)RX", recursive=True)
        stamp.write_text(sid, encoding="ascii")
    grant_database_access(data, sid, "(OI)(CI)M")
    return sid


class LocalDatabase:
    def __init__(self, directory: Path, sid: str):
        self.data = directory / "postgres16"
        self.password = directory / "postgres-password"
        self.log = directory / "postgres.log"
        self.commands_log = directory / "postgres-commands.log"
        self.bin = ROOT / "runtime" / "postgresql" / "bin"
        self.sid = sid
        self.running = False

    def _run(self, name: str, *args: str, check: bool = True):
        # initdb 会降权并重启自己。它和继承的子进程都在同一套应用内 DLL 目录查找。
        directory = postgres_path(self.bin)
        environment = {**os.environ, "PATH": directory + os.pathsep + os.environ.get("PATH", "")}
        window = subprocess.STARTUPINFO()
        window.dwFlags |= subprocess.STARTF_USESHOWWINDOW
        window.wShowWindow = subprocess.SW_HIDE
        # pg_ctl 使用 -l 让服务自行打开 postgres.log。命令输出用独立文件，避免 Windows 文件共享冲突。
        with self.commands_log.open("ab") as output:
            return subprocess.run(
                [postgres_path(self.bin / (name + ".exe")), *args],
                cwd=directory,
                env=environment,
                stdin=subprocess.DEVNULL,
                stdout=output,
                stderr=subprocess.STDOUT,
                startupinfo=window,
                check=check,
            )

    def _initialize(self, password: str) -> None:
        # 初始化完成后一次改名，断电重启不会把未完成的目录当作可用数据库。
        with tempfile.TemporaryDirectory(prefix="pg-init-", dir=self.data.parent) as work:
            directory = Path(work)
            secret_file = directory / "password"
            secret_file.write_text(password + "\n", encoding="ascii")
            staged = directory / "data"
            staged.mkdir()
            # 临时目录和密码文件在提升状态下创建时，可能没有继承普通用户的访问权限。
            grant_database_access(directory, self.sid, "(OI)(CI)M", recursive=True)
            self._run(
                "initdb",
                "-D",
                postgres_path(staged),
                "--username=digital_life",
                "--auth=scram-sha-256",
                "--encoding=UTF8",
                "--locale=C",
                "--pwfile",
                postgres_path(secret_file),
            )
            staged.rename(self.data)

    def __enter__(self) -> str:
        self.log.touch(exist_ok=True)
        grant_database_access(self.log, self.sid, "M")
        if not self.password.exists() and not self.data.exists():
            self.password.write_text(secrets.token_urlsafe(32), encoding="ascii")
        password = self.password.read_text(encoding="ascii").strip()
        if not self.data.exists():
            self._initialize(password)
        data_path = postgres_path(self.data)
        status = self._run("pg_ctl", "status", "-D", data_path, check=False)
        if status.returncode == 0:
            # 上次进程被强制结束时，可继续使用同一用户目录内的数据库。
            lines = (self.data / "postmaster.pid").read_text(encoding="utf-8").splitlines()
            port = int(lines[3])
        else:
            port = choose_port()
            self._run(
                "pg_ctl",
                "start",
                "-D",
                data_path,
                "-l",
                postgres_path(self.log),
                "-o",
                f"-h 127.0.0.1 -p {port}",
                "-w",
                "-t",
                "60",
            )
        self.running = True
        return f"postgresql+psycopg://digital_life:{password}@127.0.0.1:{port}/postgres"

    def __exit__(self, *_):
        if self.running:
            self._run(
                "pg_ctl",
                "stop",
                "-D",
                postgres_path(self.data),
                "-m",
                "fast",
                "-w",
                "-t",
                "30",
                check=False,
            )


def migrate(storage) -> Path:
    import psycopg

    from digital_life.portable_storage import StorageError, initialized

    def protect(directory: Path) -> None:
        # 在写入数据库和凭证之前收紧 ACL，避免从新位置继承对其他用户开放的权限。
        if ctypes.windll.kernel32.GetDriveTypeW(directory.anchor) not in (2, 3):
            raise StorageError("storage_path_invalid")
        try:
            grant_database_access(directory, current_user_sid(), "(OI)(CI)F")
            utility = Path(os.environ["SystemRoot"]) / "System32" / "icacls.exe"
            subprocess.run(
                [str(utility), str(directory), "/inheritance:r", "/L", "/Q"],
                creationflags=subprocess.CREATE_NO_WINDOW,
                check=True,
                stdout=sys.stdout,
                stderr=sys.stderr,
            )
        except subprocess.CalledProcessError as error:
            raise StorageError("storage_path_unavailable") from error

    def verify(directory: Path) -> None:
        if not initialized(directory):
            raise StorageError("storage_copy_invalid")
        try:
            with LocalDatabase(directory, current_user_sid()) as database_url:
                with psycopg.connect(
                    database_url.replace("postgresql+psycopg:", "postgresql:", 1),
                    connect_timeout=5,
                ) as connection:
                    if not connection.execute(
                        "SELECT EXISTS (SELECT 1 FROM characters)"
                    ).fetchone()[0]:
                        raise StorageError("storage_copy_invalid")
        except (psycopg.Error, subprocess.CalledProcessError) as error:
            raise StorageError("storage_database_unreadable") from error
        if (directory / "postgres16" / "postmaster.pid").exists():
            raise StorageError("storage_database_running")

    return storage.apply_pending(protect=protect, verify=verify)


def start_application(directory: Path, storage, *, storage_page: bool) -> list[str] | None:
    # 导入启动器前固定运行数据路径。不同版本的 EXE 共用同一份角色资料。
    os.environ["DIGITAL_LIFE_CONFIG_DIR"] = str(directory)
    os.environ["DL_LOCAL_CONSOLE_DIR"] = str(directory / "console")
    os.environ["DL_PORTABLE_HOME"] = str(storage.home)
    os.environ["DL_PORTABLE_APP_DIR"] = str(ROOT)

    from launcher import configure, start, verify_target
    from update_manager import boot_portable
    from update_records import write_record

    from digital_life.local_console import login_url

    console = directory / "console"
    console.mkdir(exist_ok=True)
    ready = console / "ready.json"
    info = verify_target()
    candidate = boot_portable(directory / "updates", info)
    if candidate is not None:
        return [str(candidate), "/S"]
    try:
        ready.unlink(missing_ok=True)
        for name in (
            "exit",
            "open-browser",
            "open-window.json",
            "window-state.json",
            "window.stop",
        ):
            (console / name).unlink(missing_ok=True)
        sid = prepare_database_access(directory)
        with LocalDatabase(directory, sid) as database_url:
            if not (directory / ".env").exists():
                configure(database_url)
            os.environ.update(
                DL_DATABASE_URL=database_url,
                DL_PORT=str(choose_port()),
                DL_CONSOLE_ORIGIN="",
            )

            show_storage = storage_page

            def open_console(origin: str) -> None:
                nonlocal show_storage
                write_record(ready, {"origin": origin, "pid": os.getpid()})
                write_record(
                    console / "open-window.json",
                    {"url": login_url(origin, console, storage_page=show_storage)},
                )
                show_storage = False

            def open_browser(origin: str) -> None:
                try:
                    webbrowser.open(login_url(origin, console))
                except (OSError, webbrowser.Error):
                    print("Could not open the browser.", file=sys.stderr, flush=True)

            start(
                info,
                headless=False,
                channel_config=None,
                console_ready=open_console,
                open_browser=open_browser,
                stop_requested=storage.pending,
            )
    finally:
        ready.unlink(missing_ok=True)
    # 先关停数据库，再启动新的进程重新读取资料路径和各模块的目录配置。
    if storage.pending():
        return [sys.executable, str(ROOT / "portable_windows.py")]
    return None


def acquire_lock(path: Path, stack: ExitStack) -> bool:
    import msvcrt

    handle = stack.enter_context(path.open("a+b"))
    handle.seek(0)
    try:
        msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
    except OSError:
        return False
    return True


def reveal_console(directory: Path) -> None:
    if (directory / "console").is_dir():
        (directory / "console" / "open").touch()


def main() -> None:
    # _pth 隔离模式不会把被执行脚本的目录自动加进模块搜索路径。
    sys.path.insert(0, str(ROOT))
    from digital_life.portable_storage import PortableStorage, StorageError

    home = Path(os.environ.get("DL_PORTABLE_HOME") or ROOT.parent.parent).resolve()
    default = home / "data"
    storage = PortableStorage(home)
    log_path = home / "startup.log"
    try:
        home.mkdir(parents=True, exist_ok=True)
        with ExitStack() as locks:
            if not acquire_lock(home / "application.lock", locks):
                reveal_console(storage.current())
                return
            directory = storage.current()
            legacy_lock = directory == default or (default / ".env").is_file()
            if legacy_lock:
                default.mkdir(exist_ok=True)
                # 旧版 EXE 只检查默认目录内的锁，迁走资料后仍保护这份备份。
                if not acquire_lock(default / "application.lock", locks):
                    reveal_console(default)
                    return
            pending = storage.pending()
            if pending:
                log_path = home / "storage-move.log"
                with (
                    log_path.open("a", encoding="utf-8") as log,
                    redirect_stdout(log),
                    redirect_stderr(log),
                ):
                    moved = migrate(storage)
                if moved == default and not legacy_lock:
                    if not acquire_lock(default / "application.lock", locks):
                        reveal_console(default)
                        return
                directory = moved
            log_path = directory / "startup.log"
            failure = directory / "startup.failed"
            failure.unlink(missing_ok=True)
            try:
                with (
                    log_path.open("a", encoding="utf-8") as log,
                    redirect_stdout(log),
                    redirect_stderr(log),
                ):
                    command = start_application(directory, storage, storage_page=pending)
            except (Exception, SystemExit):
                failure.touch()
                raise
        if command is not None:
            subprocess.Popen(command, cwd=ROOT)
    except (Exception, SystemExit) as error:
        unavailable = (
            isinstance(error, StorageError) and str(error) == "storage_current_unavailable"
        )
        try:
            with log_path.open("a", encoding="utf-8") as log:
                traceback.print_exc(file=log)
        except OSError:
            pass
        message = "本机启动失败，请重新打开数字生命。"
        if unavailable:
            message = "找不到当前角色资料。请接回保存资料的磁盘，然后重新打开数字生命。"
        message += f"\n\n启动记录保存在\n{log_path}"
        if os.environ.get("DIGITAL_LIFE_PORTABLE_NO_BROWSER") != "1":
            ctypes.windll.user32.MessageBoxW(None, message, "数字生命", 0x10)
        raise SystemExit(1) from None


if __name__ == "__main__":
    main()
