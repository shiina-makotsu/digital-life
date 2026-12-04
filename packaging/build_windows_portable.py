"""在 Windows 构建机上生成无需安装依赖的便携 EXE。"""

import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from smoke_windows_portable import clean_environment, print_startup_logs, wait_for

PACKAGING = Path(__file__).resolve().parent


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
    shutil.copytree(
        source / "Lib",
        target / "Lib",
        ignore=shutil.ignore_patterns(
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
    (target / "python312._pth").write_text(
        ".\nDLLs\nLib\nLib\\site-packages\nimport site\n", encoding="ascii"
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


def copy_postgres(source: Path, target: Path) -> None:
    bin_directory = target / "bin"
    bin_directory.mkdir(parents=True)
    for name in ("postgres.exe", "initdb.exe", "pg_ctl.exe"):
        shutil.copyfile(source / "bin" / name, bin_directory / name)
    for dll in (source / "bin").glob("*.dll"):
        shutil.copyfile(dll, bin_directory / dll.name)
    redist = postgres_runtime()
    for name in ("msvcp140.dll", "vcruntime140.dll", "vcruntime140_1.dll"):
        shutil.copyfile(redist / name, bin_directory / name)
    shutil.copytree(
        source / "lib", target / "lib", ignore=shutil.ignore_patterns("*.pdb", "*.lib", "*.a")
    )
    shutil.copytree(source / "share", target / "share")
    for path in source.iterdir():
        if path.is_file() and path.name.lower().startswith(
            ("copying", "copyright", "license", "notice")
        ):
            shutil.copyfile(path, target / path.name)


def verify_staged_startup(stage: Path, python: Path) -> None:
    # 发行目录和本机数据目录都用干净路径先跑建库与启动，失败时立即输出运行记录。
    with tempfile.TemporaryDirectory(prefix="数字生命 stage ") as work:
        home = Path(work)
        data = home / "data"
        environment = clean_environment(home)
        subprocess.run(
            [str(python), "-c", "import ctypes, alembic, psycopg, digital_life.local_console"],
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
                raise


def build(stage: Path, wheel: Path, output: Path, postgres: Path, makensis: Path) -> Path:
    runtime = stage / "runtime"
    copy_python(runtime / "python", stage, wheel)
    copy_postgres(postgres, runtime / "postgresql")
    shutil.copyfile(PACKAGING / "portable_windows.py", stage / "portable_windows.py")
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
    verify_staged_startup(stage, runtime / "python" / "python.exe")
    for cache in stage.rglob("__pycache__"):
        if cache.is_dir():
            shutil.rmtree(cache)
    file = output / f"digital-life-{info['version']}-windows-x86_64-portable.exe"
    subprocess.run(
        [
            str(makensis),
            f"/DDL_STAGE={stage}",
            f"/DDL_OUTPUT={file}",
            f"/DDL_VERSION={info['version']}",
            str(PACKAGING / "windows-portable.nsi"),
        ],
        check=True,
    )
    with file.open("rb") as stream:
        digest = hashlib.file_digest(stream, "sha256").hexdigest()
    file.with_suffix(".exe.sha256").write_text(f"{digest}  {file.name}\n", encoding="ascii")
    return file
