"""在 Windows 构建机上生成无需安装依赖的便携 EXE。"""

import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
from base64 import b64encode
from pathlib import Path, PureWindowsPath
from zipfile import ZipFile, ZipInfo

from smoke_windows_portable import clean_environment, print_startup_logs, wait_for

PACKAGING = Path(__file__).resolve().parent
CONSOLE_ASSETS = PACKAGING.parent / "src/digital_life/api/monitor_assets"
CONSOLE_ENTRY = {
    "entry.js",
    "package.json",
    "console-window.js",
    "console-bootstrap.js",
    "digital-life.ico",
}


def write_runtime_zip(
    source: Path, archive_path: Path, *, prefix: Path = Path(), ignore: tuple[str, ...] = ()
) -> None:
    skip = shutil.ignore_patterns(*ignore)
    # Keep the internal ZIP stored so Python can load encodings during initialization.
    # Fixed ZIP metadata lets unchanged libraries match across releases.
    with ZipFile(archive_path, "w") as archive:
        for directory, folders, names in source.walk():
            excluded = skip(str(directory), folders + names)
            folders[:] = sorted(set(folders) - excluded)
            for name in sorted(set(names) - excluded):
                path = directory / name
                member = prefix / path.relative_to(source)
                with (
                    path.open("rb") as stream,
                    archive.open(ZipInfo(member.as_posix()), "w") as out,
                ):
                    shutil.copyfileobj(stream, out)
        print(f"Bundled {len(archive.infolist())} files into {archive_path.name}.", flush=True)


def copy_python(target: Path, stage: Path, wheel: Path) -> None:
    source = Path(sys.base_prefix)
    target.mkdir(parents=True)
    for name in ("python.exe", "pythonw.exe", "python312.dll", "python3.dll", "LICENSE.txt"):
        shutil.copyfile(source / name, target / name)
    for dll in source.glob("vcruntime*.dll"):
        shutil.copyfile(dll, target / dll.name)
    shutil.copytree(
        source / "DLLs",
        target / "DLLs",
        ignore=shutil.ignore_patterns("_tkinter.*", "tk*.dll", "tcl*.dll"),
    )
    write_runtime_zip(
        source / "Lib",
        target / "python312.zip",
        ignore=(
            "site-packages",
            "test",
            "tests",
            "__pycache__",
            "ensurepip",
            "idlelib",
            "tkinter",
            "turtledemo",
            "*.pyc",
            "*.pdb",
        ),
    )
    site = target / "Lib" / "site-packages"
    site.mkdir(parents=True)
    for args in (
        ("--require-hashes", "--only-binary=:all:", "-r", str(stage / "requirements.lock")),
        ("--no-deps", str(wheel)),
    ):
        subprocess.run(
            [sys.executable, "-m", "pip", "install", "--no-compile", "--target", str(site), *args],
            check=True,
        )
    # 客户端只需要模块，构建机生成的 CLI 脚本含有不可移植的解释器路径。
    shutil.rmtree(site / "bin", ignore_errors=True)
    # Windows 的 zoneinfo 通过 importlib.resources 从 tzdata 读取时区库。
    tzdata = site / "tzdata"
    write_runtime_zip(tzdata, target / "tzdata.zip", prefix=Path("tzdata"))
    shutil.rmtree(tzdata)
    (target / "python312._pth").write_text(
        ".\nDLLs\npython312.zip\ntzdata.zip\nLib\\site-packages\nimport site\n", encoding="ascii"
    )


def postgres_runtime() -> Path:
    installer = Path(os.environ["ProgramFiles(x86)"]) / "Microsoft Visual Studio" / "Installer"
    installed = subprocess.check_output(
        [
            str(installer / "vswhere.exe"),
            "-latest",
            "-products",
            "*",
            "-requires",
            "Microsoft.VisualStudio.Component.VC.Tools.x86.x64",
            "-property",
            "installationPath",
            "-utf8",
        ],
        encoding="utf-8",
    ).strip()
    root = Path(installed) / "VC" / "Redist" / "MSVC"
    # PostgreSQL 的 ICU 传递依赖 msvcp140，在宿主机 PATH 中发现它不代表发行包完整。
    candidates = (
        item
        for item in root.glob("*/x64/Microsoft.VC*.CRT")
        if (item / "msvcp140.dll").is_file()
        and all(part.isdecimal() for part in item.parent.parent.name.split("."))
    )
    selected = max(
        candidates,
        key=lambda item: tuple(map(int, item.parent.parent.name.split("."))),
        default=None,
    )
    if selected is None:
        raise RuntimeError(
            "The Visual C++ x64 Redistributable files were not found in Visual Studio."
        )
    return selected


def windows_sdk_redist() -> Path:
    kits = Path(os.environ["ProgramFiles(x86)"]) / "Windows Kits" / "10" / "Redist"
    dated = sorted(kits.glob("*/ucrt/DLLs/x64"), reverse=True)
    for candidate in (*dated, kits / "ucrt" / "DLLs" / "x64"):
        if (candidate / "ucrtbase.dll").is_file():
            return candidate
    raise RuntimeError("The Windows SDK x64 Universal CRT Redistributable directory was not found.")


def copy_postgres(source: Path, target: Path) -> None:
    bin_directory = target / "bin"
    bin_directory.mkdir(parents=True)
    for name in ("postgres.exe", "initdb.exe", "pg_ctl.exe"):
        shutil.copyfile(source / "bin" / name, bin_directory / name)
    for dll in (source / "bin").glob("*.dll"):
        shutil.copyfile(dll, bin_directory / dll.name)
    # 两组再分发文件均从正式 SDK 取得，保证裸系统可以解析依赖和 API 转发器。
    for directory in (postgres_runtime(), windows_sdk_redist()):
        for dll in directory.glob("*.dll"):
            shutil.copyfile(dll, bin_directory / dll.name)
    shutil.copytree(
        source / "lib", target / "lib", ignore=shutil.ignore_patterns("*.pdb", "*.lib", "*.a")
    )
    shutil.copytree(source / "share", target / "share")
    for path in source.iterdir():
        if path.is_file() and path.name.lower().startswith(
            ("copying", "copyright", "license", "notice")
        ):
            shutil.copyfile(path, target / path.name)


def diagnose_loader(program: Path, env: dict[str, str], *args: str) -> None:
    debugger = Path(os.environ["ProgramFiles(x86)"]) / "Windows Kits" / "10" / "Debuggers" / "x64"
    gflags, cdb = debugger / "gflags.exe", debugger / "cdb.exe"
    if not (gflags.is_file() and cdb.is_file()):
        print("Windows SDK loader debugger is unavailable on this runner.", flush=True)
        return
    # 只在隔离的构建机发生加载错误时开启日志，随后还原标记。
    flags = [str(gflags), "/i", program.name]
    subprocess.run([*flags, "+sls"], env=env, check=True)
    try:
        trace = subprocess.run(
            [str(cdb), "-o", "-g", "-G", "-c", "g;q", str(program), *args],
            env=env,
            cwd=program.parent,
            capture_output=True,
            timeout=25,
        )
        lines = (trace.stdout + b"\n" + trace.stderr).decode(errors="replace").splitlines()
        errors = [line for line in lines if "ERROR:" in line or "Parent Module:" in line]
        for line in (*errors[:80], *lines[-18:]):
            print(line.encode("ascii", "backslashreplace").decode("ascii"), flush=True)
    finally:
        subprocess.run([*flags, "-sls"], env=env, check=False)


def verify_staged_startup(stage: Path, python: Path, postgres: Path) -> None:
    # 发行目录和本机数据目录都用干净路径先跑建库与启动，失败时立即输出运行记录。
    with tempfile.TemporaryDirectory(prefix="数字生命 stage ") as work:
        home = Path(work)
        data = home / "data"
        environment = {**clean_environment(home / "local-app-data"), "DL_PORTABLE_HOME": str(home)}
        updates = data / "updates"
        updates.mkdir(parents=True)
        (updates / "policy.json").write_text(
            '{"automatic_check":false,"automatic_update":false}', encoding="utf-8"
        )
        binaries = stage / "runtime" / "postgresql" / "bin"
        for name in ("initdb.exe", "postgres.exe", "pg_ctl.exe"):
            program = binaries / name
            check = subprocess.run([str(program), "--version"], env=environment, timeout=20)
            if check.returncode:
                print(
                    f"Bundled {name} loader exit: 0x{check.returncode & 0xFFFFFFFF:08x}", flush=True
                )
                original = subprocess.run(
                    [str(postgres / "bin" / name), "--version"], env=environment, timeout=20
                )
                print(
                    f"Upstream {name} isolated loader exit: 0x{original.returncode & 0xFFFFFFFF:08x}",
                    flush=True,
                )
                print(
                    "DLLs in the bundled PostgreSQL directory:",
                    sorted(p.name for p in binaries.glob("*.dll")),
                    flush=True,
                )
                diagnose_loader(program, environment, "--version")
                check.check_returncode()
        subprocess.run(
            [
                str(python),
                "-c",
                "import ctypes, encodings, tzdata, alembic, psycopg, digital_life.local_console; "
                "from zoneinfo import ZoneInfo, reset_tzpath; "
                "assert 'python312.zip' in encodings.__file__; "
                "assert 'tzdata.zip' in tzdata.__file__; "
                "reset_tzpath([]); ZoneInfo('Asia/Shanghai')",
            ],
            env=environment,
            cwd=stage,
            check=True,
        )
        with subprocess.Popen(
            [str(python), str(stage / "portable_windows.py")],
            cwd=stage,
            env=environment,
            creationflags=subprocess.CREATE_NO_WINDOW,
        ) as process:
            try:

                def server_ready():
                    if process.poll() is not None:
                        raise RuntimeError(
                            f"Staged Windows launch exited with {process.returncode}."
                        )
                    return (data / "console" / "ready.json").is_file()

                wait_for(server_ready, "Staged Windows launch did not become ready", seconds=95)
                (data / "console" / "exit").touch()
                if process.wait(timeout=55):
                    raise RuntimeError(
                        f"Staged Windows launch could not exit cleanly ({process.returncode})."
                    )
            except Exception:
                if process.poll() is None:
                    process.kill()
                    process.wait(timeout=5)
                print_startup_logs(data)
                if not (data / "postgres16" / "PG_VERSION").is_file():
                    with tempfile.TemporaryDirectory(prefix="dl-pg-loader-") as report:
                        env = {
                            **environment,
                            "PATH": str(binaries) + os.pathsep + environment["PATH"],
                        }
                        diagnose_loader(
                            binaries / "initdb.exe",
                            env,
                            "--no-sync",
                            "-D",
                            str(Path(report) / "db"),
                            "--auth=trust",
                            "--locale=C",
                        )
                raise


def stage_console(stage: Path) -> None:
    target = stage / "desktop/resources/app/console-ui"
    target.mkdir()
    for name in (
        "console.html",
        "console.css",
        "console-shell.js",
        "makotsu-portrait.webp",
        "pixel-house.png",
        "scene-idle.webp",
        "console-overview.html",
        "console-persona.html",
        "console-scenes.html",
        "console-projects.html",
        "console-plugins.html",
        "console-skills.html",
        "console-server.html",
    ):
        shutil.copyfile(CONSOLE_ASSETS / name, target / name)


def payload_component(path: Path) -> int:
    parts = path.parts
    if parts[:2] == ("runtime", "postgresql"):
        return 2
    if parts[0] != "desktop":
        return 1
    if parts[:2] == ("desktop", "bundled"):
        return 3
    if parts[:3] == ("desktop", "resources", "app"):
        return 0 if parts[3] == "console-ui" or parts[3] in CONSOLE_ENTRY else 3
    return 0


def write_payload_script(stage: Path, extracts: Path) -> str:
    files = sorted(
        (path.relative_to(stage) for path in stage.rglob("*") if path.is_file()),
        key=lambda path: (payload_component(path), path),
    )
    print(f"The portable payload contains {len(files)} files.", flush=True)
    payload_id = hashlib.sha256()
    with extracts.open("w", encoding="utf-8-sig") as prepare:
        component = 0
        on_complete = ("LaunchConsole", "OpenDatabaseStage", "StartCore")
        for index, path in enumerate(files):
            while payload_component(path) > component:
                prepare.write(f"  Call {on_complete[component]}\n")
                component += 1
            with (stage / path).open("rb") as stream:
                size = os.fstat(stream.fileno()).st_size
                digest = b64encode(hashlib.file_digest(stream, "sha256").digest()).decode("ascii")
            payload_id.update(f"{path.as_posix()}\0{size}\0{digest}\n".encode())
            windows_path = PureWindowsPath(path)
            name = str(windows_path).replace("$", "$$")
            parent = str(windows_path.parent).replace("$", "$$")
            # The first window must not wait for hashing or copying another version's files.
            reuse_previous = int(component > 0)
            prepare.write(
                f'  !insertmacro PayloadFile {index} "{name}" "{parent}" '
                f'"{size}" "{digest}" {reuse_previous}\n'
            )
        for callback in on_complete[component:]:
            prepare.write(f"  Call {callback}\n")
    return payload_id.hexdigest()


def build(stage: Path, wheel: Path, output: Path, postgres: Path, makensis: Path) -> Path:
    runtime = stage / "runtime"
    copy_python(runtime / "python", stage, wheel)
    copy_postgres(postgres, runtime / "postgresql")
    shutil.copyfile(PACKAGING / "portable_windows.py", stage / "portable_windows.py")
    shutil.copyfile(
        PACKAGING / "digital-life.ico", stage / "desktop" / "resources" / "app" / "digital-life.ico"
    )
    stage_console(stage)
    if not any(
        path.is_file() and path.name.lower().startswith(("copyright", "license"))
        for path in (runtime / "postgresql").iterdir()
    ):
        raise RuntimeError("The PostgreSQL distribution is missing its redistribution notice.")
    release = stage / "release.json"
    info = json.loads(release.read_text(encoding="utf-8"))
    info["portable"] = True
    release.write_text(json.dumps(info, indent=2) + "\n", encoding="utf-8")
    shutil.rmtree(stage / "wheels")
    shutil.rmtree(stage / "docs")
    for name in ("requirements.lock", "run.cmd"):
        (stage / name).unlink()
    verify_staged_startup(stage, runtime / "python" / "python.exe", postgres)
    (runtime / "postgresql" / "owner-access").unlink(missing_ok=True)
    for cache in stage.rglob("__pycache__"):
        if cache.is_dir():
            shutil.rmtree(cache)
    file = output / f"digital-life-{info['version']}-windows-x86_64-portable.exe"
    with tempfile.TemporaryDirectory(prefix="dl-payload-") as directory:
        extracts = Path(directory) / "payload-prepare.nsh"
        payload_id = write_payload_script(stage, extracts)
        subprocess.run(
            [
                str(makensis),
                "/INPUTCHARSET",
                "UTF8",
                f"/DDL_STAGE={stage}",
                f"/DDL_OUTPUT={file}",
                f"/DDL_VERSION={info['version']}",
                f"/DDL_PAYLOAD_ID={payload_id}",
                f"/DDL_FILE_PREPARE={extracts}",
                str(PACKAGING / "windows-portable.nsi"),
            ],
            check=True,
        )
    with file.open("rb") as stream:
        digest = hashlib.file_digest(stream, "sha256").hexdigest()
    file.with_suffix(".exe.sha256").write_text(f"{digest}  {file.name}\n", encoding="ascii")
    return file
