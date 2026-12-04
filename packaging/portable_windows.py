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


def prepare_database_access(data: Path) -> str:
    # PostgreSQL 会禁用管理员组权限。显式给当前用户 SID 授权，使同一用户降权后仍可读写。
    system = Path(os.environ["SystemRoot"]) / "System32"
    current = subprocess.check_output(
        [str(system / "whoami.exe"), "/user", "/fo", "csv", "/nh"],
        creationflags=subprocess.CREATE_NO_WINDOW,
    ).decode("utf-8", errors="replace")
    _, sid = next(csv.reader(current.splitlines(), skipinitialspace=True))
    if not sid.startswith("S-1-") or not all(part.isdecimal() for part in sid[4:].split("-")):
        raise RuntimeError("Windows did not report a valid account SID.")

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


def start_application(directory: Path) -> None:
    # 导入启动器前固定运行数据路径。不同版本的 EXE 共用同一份角色资料。
    os.environ["DIGITAL_LIFE_CONFIG_DIR"] = str(directory)
    os.environ["DL_LOCAL_CONSOLE_DIR"] = str(directory / "console")
    # _pth 隔离模式不会把被执行脚本的目录自动加进模块搜索路径。
    sys.path.insert(0, str(ROOT))
    import msvcrt

    from launcher import configure, start, verify_target
    from update_manager import boot_portable
    from update_records import write_record

    from digital_life.local_console import login_url

    console = directory / "console"
    console.mkdir(exist_ok=True)
    ready = console / "ready.json"
    candidate = None
    with (directory / "application.lock").open("a+b") as lock:
        lock.seek(0)
        try:
            msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
        except OSError:
            (console / "open").touch()
            return
        try:
            info = verify_target()
            candidate = boot_portable(directory / "updates", info)
            if candidate is None:
                ready.unlink(missing_ok=True)
                (console / "exit").unlink(missing_ok=True)
                sid = prepare_database_access(directory)
                with LocalDatabase(directory, sid) as database_url:
                    if not (directory / ".env").exists():
                        configure(database_url)
                    os.environ.update(
                        DL_DATABASE_URL=database_url,
                        DL_PORT=str(choose_port()),
                        DL_CONSOLE_ORIGIN="",
                    )

                    def open_console(origin: str) -> None:
                        write_record(ready, {"origin": origin, "pid": os.getpid()})
                        if os.environ.get("DIGITAL_LIFE_PORTABLE_NO_BROWSER") != "1":
                            webbrowser.open(login_url(origin, console))

                    start(info, headless=False, channel_config=None, console_ready=open_console)
        finally:
            if candidate is None:
                ready.unlink(missing_ok=True)
            lock.seek(0)
            msvcrt.locking(lock.fileno(), msvcrt.LK_UNLCK, 1)
    if candidate is not None:
        subprocess.Popen([str(candidate), "/S"], cwd=directory)


def main() -> None:
    home = Path(
        os.environ.get("DIGITAL_LIFE_PORTABLE_HOME")
        or (Path(os.environ["LOCALAPPDATA"]) / "DigitalLife")
    ).resolve()
    directory = home / "data"
    try:
        directory.mkdir(parents=True, exist_ok=True)
        with (directory / "startup.log").open("a", encoding="utf-8") as log:
            sys.stdout = sys.stderr = log
            failure = directory / "startup.failed"
            failure.unlink(missing_ok=True)
            try:
                start_application(directory)
            except (Exception, SystemExit):
                traceback.print_exc(file=log)
                failure.touch()
                raise
    except (Exception, SystemExit):
        message = (
            f"本机启动失败，请重新打开数字生命。\n\n启动记录保存在\n{directory / 'startup.log'}"
        )
        if os.environ.get("DIGITAL_LIFE_PORTABLE_NO_BROWSER") != "1":
            ctypes.windll.user32.MessageBoxW(None, message, "数字生命", 0x10)
        raise SystemExit(1) from None


if __name__ == "__main__":
    main()
