"""便携 EXE 解包后的入口，负责当前用户的数据库和首次启动。"""

import csv
import ctypes
import os
import re
import secrets
import socket
import subprocess
import sys
import tempfile
import time
import traceback
import webbrowser
from contextlib import ExitStack, contextmanager, redirect_stderr, redirect_stdout, suppress
from ctypes import wintypes
from pathlib import Path
from string import ascii_uppercase

ROOT = Path(__file__).resolve().parent
DDD_REMOVE_DEFINITION = 0x02
DDD_EXACT_MATCH_ON_REMOVE = 0x04
DDD_NO_BROADCAST_SYSTEM = 0x08
ERROR_FILE_NOT_FOUND = 2


def postgres_directory(path: Path, resources: ExitStack) -> Path:
    if str(path).isascii():
        return path
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    get_short_path = kernel.GetShortPathNameW
    get_short_path.argtypes = (wintypes.LPCWSTR, wintypes.LPWSTR, wintypes.DWORD)
    get_short_path.restype = wintypes.DWORD
    needed = get_short_path(str(path), None, 0)
    if needed:
        buffer = ctypes.create_unicode_buffer(needed)
        if 0 < get_short_path(str(path), buffer, needed) < needed and buffer.value.isascii():
            return Path(buffer.value)
    # 禁用 8.3 时，GetShortPathNameW 也可能成功并直接返回原中文路径。
    # 只让数据库进程使用登录会话内的盘符，界面、ACL 和资料操作仍使用真实目录。
    return reserve_postgres_drive(kernel, path, resources)


@contextmanager
def drive_allocation(kernel):
    create = kernel.CreateMutexW
    create.argtypes = (ctypes.c_void_p, wintypes.BOOL, wintypes.LPCWSTR)
    create.restype = wintypes.HANDLE
    wait = kernel.WaitForSingleObject
    wait.argtypes = (wintypes.HANDLE, wintypes.DWORD)
    wait.restype = wintypes.DWORD
    kernel.ReleaseMutex.argtypes = (wintypes.HANDLE,)
    kernel.CloseHandle.argtypes = (wintypes.HANDLE,)
    mutex = create(None, False, r"Local\DigitalLife.PostgreSQL.Paths")
    if not mutex:
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        result = wait(mutex, 10_000)
        if result == 0xFFFFFFFF:
            raise ctypes.WinError(ctypes.get_last_error())
        if result not in (0, 0x80):
            raise OSError("等待分配 PostgreSQL 临时盘符超时。")
        try:
            yield
        finally:
            kernel.ReleaseMutex(mutex)
    finally:
        kernel.CloseHandle(mutex)


def reserve_postgres_drive(kernel, path: Path, resources: ExitStack) -> Path:
    query = kernel.QueryDosDeviceW
    query.argtypes = (wintypes.LPCWSTR, wintypes.LPWSTR, wintypes.DWORD)
    query.restype = wintypes.DWORD
    define = kernel.DefineDosDeviceW
    define.argtypes = (wintypes.DWORD, wintypes.LPCWSTR, wintypes.LPCWSTR)
    define.restype = wintypes.BOOL
    target = str(path)
    current = ctypes.create_unicode_buffer(1024)
    with drive_allocation(kernel):
        for letter in reversed(ascii_uppercase[3:]):
            drive = letter + ":"
            if (
                query(drive, current, len(current))
                or ctypes.get_last_error() != ERROR_FILE_NOT_FOUND
            ):
                continue
            if not define(DDD_NO_BROADCAST_SYSTEM, drive, target):
                raise ctypes.WinError(ctypes.get_last_error())
            resources.callback(release_postgres_drive, define, drive, target)
            alias = Path(drive + "\\")
            if not alias.samefile(path):
                raise OSError("PostgreSQL 临时盘符指向的目录发生变化。")
            return alias
    raise OSError("当前登录会话没有可供 PostgreSQL 使用的临时盘符。")


def release_postgres_drive(define, drive: str, target: str) -> None:
    # 精确匹配本次创建的映射，保留该盘符的其他定义。
    flags = DDD_NO_BROADCAST_SYSTEM | DDD_EXACT_MATCH_ON_REMOVE | DDD_REMOVE_DEFINITION
    if not define(flags, drive, target):
        error = ctypes.WinError(ctypes.get_last_error())
        print(f"释放 PostgreSQL 临时盘符 {drive} 失败。{error}", file=sys.stderr, flush=True)


def choose_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as port:
        port.bind(("127.0.0.1", 0))
        return port.getsockname()[1]


def grant_database_access(
    path: Path, sid: str, permissions: str, *, recursive: bool = False
) -> None:
    args = ["/grant", f"*{sid}:{permissions}", "/L", "/Q"]
    if recursive:
        args.append("/T")
    run_icacls(path, *args)


def run_icacls(path: Path, *args: str) -> None:
    utility = Path(os.environ["SystemRoot"]) / "System32" / "icacls.exe"
    result = subprocess.run(
        [str(utility), str(path), *args],
        creationflags=subprocess.CREATE_NO_WINDOW,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
    )
    try:
        result.check_returncode()
    except subprocess.CalledProcessError as error:
        error.add_note(result.stdout.decode("oem", errors="replace").strip())
        raise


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
        self.directory = directory
        self.data = directory / "postgres16"
        self.password = directory / "postgres-password"
        self.log = directory / "postgres.log"
        self.commands_log = directory / "postgres-commands.log"
        self.sid = sid

    def _run(self, name: str, *args: str, check: bool = True):
        # initdb 会降权并重启自己。它和继承的子进程都在同一套应用内 DLL 目录查找。
        directory = str(self.bin)
        environment = {**os.environ, "PATH": directory + os.pathsep + os.environ.get("PATH", "")}
        window = subprocess.STARTUPINFO()
        window.dwFlags |= subprocess.STARTF_USESHOWWINDOW
        window.wShowWindow = subprocess.SW_HIDE
        # pg_ctl 使用 -l 让服务自行打开 postgres.log。命令输出用独立文件，避免 Windows 文件共享冲突。
        with self.commands_log.open("a+b") as output:
            start = output.seek(0, os.SEEK_END)
            result = subprocess.run(
                [str(self.bin / (name + ".exe")), *args],
                cwd=directory,
                env=environment,
                stdin=subprocess.DEVNULL,
                stdout=output,
                stderr=subprocess.STDOUT,
                startupinfo=window,
            )
            if check:
                try:
                    result.check_returncode()
                except subprocess.CalledProcessError as error:
                    end = output.seek(0, os.SEEK_END)
                    output.seek(max(start, end - 4096))
                    details = output.read()
                    try:
                        rendered = details.decode("utf-8")
                    except UnicodeDecodeError:
                        rendered = details.decode("mbcs", errors="replace")
                    error.add_note(f"数据库命令记录保存在 {self.commands_log}\n{rendered.strip()}")
                    raise
            return result

    def _initialize(self, password: str) -> None:
        # 初始化完成后一次改名，断电重启不会把未完成的目录当作可用数据库。
        with tempfile.TemporaryDirectory(prefix="pg-init-", dir=self.data.parent) as work:
            directory = Path(work)
            database_work = self.pg_directory / directory.name
            secret_file = directory / "password"
            secret_file.write_text(password + "\n", encoding="ascii")
            staged = directory / "data"
            staged.mkdir()
            # 临时目录和密码文件在提升状态下创建时，可能没有继承普通用户的访问权限。
            grant_database_access(directory, self.sid, "(OI)(CI)M", recursive=True)
            self._run(
                "initdb",
                "-D",
                str(database_work / staged.name),
                "--username=digital_life",
                "--auth=scram-sha-256",
                "--encoding=UTF8",
                "--locale=C",
                "--pwfile",
                str(database_work / secret_file.name),
            )
            staged.rename(self.data)

    def __enter__(self) -> str:
        with ExitStack() as resources:
            self.bin = postgres_directory(ROOT / "runtime" / "postgresql", resources) / "bin"
            self.pg_directory = postgres_directory(self.directory, resources)
            try:
                url = self._start()
            except (OSError, subprocess.CalledProcessError):
                if (self.data / "postmaster.pid").is_file():
                    # pg_ctl 等待超时时数据库仍可能启动，保留它使用的映射。
                    resources.pop_all()
                raise
            self.resources = resources.pop_all()
            return url

    def _start(self) -> str:
        self.log.touch(exist_ok=True)
        grant_database_access(self.log, self.sid, "M")
        if not self.password.exists() and not self.data.exists():
            self.password.write_text(secrets.token_urlsafe(32), encoding="ascii")
        password = self.password.read_text(encoding="ascii").strip()
        if not self.data.exists():
            self._initialize(password)
        data_path = str(self.pg_directory / self.data.name)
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
                str(self.pg_directory / self.log.name),
                "-o",
                f"-h 127.0.0.1 -p {port}",
                "-w",
                "-t",
                "60",
            )
        return f"postgresql+psycopg://digital_life:{password}@127.0.0.1:{port}/postgres"

    def __exit__(self, *_):
        with self.resources:
            try:
                self._run(
                    "pg_ctl",
                    "stop",
                    "-D",
                    str(self.pg_directory / self.data.name),
                    "-m",
                    "fast",
                    "-w",
                    "-t",
                    "30",
                    check=False,
                )
            finally:
                if (self.data / "postmaster.pid").exists():
                    # 服务仍可能在使用映射，保留到本次 Windows 登录会话结束。
                    self.resources.pop_all()


def migrate(storage) -> Path:
    import psycopg

    from digital_life.portable_storage import StorageError, initialized

    def protect(directory: Path) -> None:
        # 在写入数据库和凭证之前收紧 ACL，避免从新位置继承对其他用户开放的权限。
        if ctypes.windll.kernel32.GetDriveTypeW(directory.anchor) not in (2, 3):
            raise StorageError("storage_path_invalid")
        try:
            grant_database_access(directory, current_user_sid(), "(OI)(CI)F")
            run_icacls(directory, "/inheritance:r", "/L", "/Q")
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
        except (OSError, psycopg.Error, subprocess.CalledProcessError) as error:
            raise StorageError("storage_database_unreadable") from error
        if (directory / "postgres16" / "postmaster.pid").exists():
            raise StorageError("storage_database_running")

    return storage.apply_pending(protect=protect, verify=verify)


def bootstrap_directory() -> Path | None:
    value = os.environ.get("DL_PORTABLE_BOOTSTRAP_DIR")
    if value:
        path = Path(value)
        if (
            path.is_absolute()
            and path.parent.resolve() == ROOT
            and re.fullmatch(r"console-\d+-\d+", path.name)
        ):
            return path
    return None


def early_window_alive(bootstrap: Path) -> bool:
    from update_records import read_record

    with suppress(OSError, ValueError):
        pid = read_record(bootstrap / "window-started.json").get("pid")
        if not isinstance(pid, int) or not 0 < pid < 2**32:
            return False
        kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel.OpenProcess.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
        kernel.OpenProcess.restype = wintypes.HANDLE
        kernel.GetExitCodeProcess.argtypes = (wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD))
        kernel.CloseHandle.argtypes = (wintypes.HANDLE,)
        process = kernel.OpenProcess(0x1000, False, pid)
        if process:
            try:
                status = wintypes.DWORD()
                return bool(kernel.GetExitCodeProcess(process, ctypes.byref(status))) and (
                    status.value == 259
                )
            finally:
                kernel.CloseHandle(process)
    return False


def signal_bootstrap(bootstrap: Path | None, event: str) -> None:
    if bootstrap is not None:
        with suppress(OSError):
            (bootstrap / event).touch()


def start_application(
    directory: Path, storage, *, storage_page: bool, bootstrap: Path | None = None
) -> list[str] | None:
    # 导入启动器前固定运行数据路径。不同版本的 EXE 共用同一份角色资料。
    os.environ["DIGITAL_LIFE_CONFIG_DIR"] = str(directory)
    os.environ["DL_LOCAL_CONSOLE_DIR"] = str(directory / "console")
    os.environ["DL_PORTABLE_HOME"] = str(storage.home)
    os.environ["DL_PORTABLE_APP_DIR"] = str(ROOT)

    from launcher import DESKTOP_SYSTEM_ENV, configure, finish, spawn, start, verify_target
    from update_manager import boot_portable
    from update_records import write_record

    from digital_life.local_console import login_url

    console = directory / "console"
    console.mkdir(exist_ok=True)
    ready = console / "ready.json"
    started_at = time.monotonic()
    info = verify_target()
    candidate = boot_portable(directory / "updates", info)
    if candidate is not None:
        signal_bootstrap(bootstrap, "stop")
        return [str(candidate), "/S"]
    host = None
    stop_file = console / "window.stop"

    def startup_phase(phase: str) -> None:
        elapsed_ms = round((time.monotonic() - started_at) * 1000)
        write_record(console / "startup.json", {"pid": os.getpid(), "phase": phase})
        print(f"Portable startup: {phase} at {elapsed_ms} ms", flush=True)

    def ensure_console() -> None:
        nonlocal host
        if host is not None and host.poll() is None:
            return
        if bootstrap is not None:
            if early_window_alive(bootstrap):
                return
            signal_bootstrap(bootstrap, "stop")
        stop_file.unlink(missing_ok=True)
        environment = {
            key: value
            for key, value in os.environ.items()
            if key.upper() in DESKTOP_SYSTEM_ENV or key.startswith("LC_")
        }
        environment.update(
            DL_DESKTOP_SURFACE="console",
            DL_DESKTOP_SUPERVISOR_PID=str(os.getpid()),
            DL_LOCAL_CONSOLE_DIR=str(console),
            DL_PORTABLE_ENTRY_EXE=os.environ.get("DL_PORTABLE_ENTRY_EXE", ""),
            DL_PORTABLE_HOME=str(storage.home),
        )
        host = spawn([str(ROOT / info["desktop"]["executable"])], environment)

    def stop_requested() -> bool:
        return (
            (console / "exit").is_file()
            or storage.pending()
            or bootstrap is not None
            and any((bootstrap / marker).is_file() for marker in ("cancel", "unpack.failed"))
        )

    completed = False
    try:
        ready.unlink(missing_ok=True)
        for name in (
            "exit",
            "open-browser",
            "open-window.json",
            "window-state.json",
            "window-started.json",
            "window.stop",
        ):
            (console / name).unlink(missing_ok=True)
        startup_phase("database")
        if bootstrap is not None:
            write_record(
                bootstrap / "supervisor.json", {"pid": os.getpid(), "directory": str(console)}
            )
        else:
            ensure_console()
        if stop_requested():
            if bootstrap is not None and not (bootstrap / "unpack.failed").is_file():
                signal_bootstrap(bootstrap, "stop")
            return None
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
                ensure_console()
                if not ready.exists():
                    startup_phase("ready")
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
                stop_requested=stop_requested,
                startup_phase=startup_phase,
                presentation_ready=(
                    None
                    if bootstrap is None
                    else lambda: (bootstrap / "presentation.ready").is_file()
                ),
            )
        completed = True
    finally:
        if host is not None:
            finish(host, stop_file=stop_file)
        ready.unlink(missing_ok=True)
        if completed and (bootstrap is not None and not (bootstrap / "unpack.failed").is_file()):
            signal_bootstrap(bootstrap, "stop")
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
    bootstrap = bootstrap_directory()
    log_path = home / "startup.log"
    try:
        home.mkdir(parents=True, exist_ok=True)
        with ExitStack() as locks:
            if not acquire_lock(home / "application.lock", locks):
                reveal_console(storage.current())
                signal_bootstrap(bootstrap, "stop")
                return
            directory = storage.current()
            legacy_lock = directory == default or (default / ".env").is_file()
            if legacy_lock:
                default.mkdir(exist_ok=True)
                # 旧版 EXE 只检查默认目录内的锁，迁走资料后仍保护这份备份。
                if not acquire_lock(default / "application.lock", locks):
                    reveal_console(default)
                    signal_bootstrap(bootstrap, "stop")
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
                        signal_bootstrap(bootstrap, "stop")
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
                    command = start_application(
                        directory, storage, storage_page=pending, bootstrap=bootstrap
                    )
            except (Exception, SystemExit):
                failure.touch()
                raise
        if command is not None:
            environment = os.environ.copy()
            environment.pop("DL_PORTABLE_BOOTSTRAP_DIR", None)
            subprocess.Popen(command, cwd=ROOT, env=environment)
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
        signal_bootstrap(bootstrap, "backend.failed")
        if bootstrap is None and os.environ.get("DIGITAL_LIFE_PORTABLE_NO_BROWSER") != "1":
            ctypes.windll.user32.MessageBoxW(None, message, "数字生命", 0x10)
        raise SystemExit(1) from None


if __name__ == "__main__":
    main()
