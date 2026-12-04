"""在 Windows 构建机上生成无需安装依赖的便携 EXE。"""

import hashlib
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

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
        ".\nDLLs\nLib\nLib/site-packages\n../..\nimport site\n", encoding="ascii"
    )


def copy_postgres(source: Path, target: Path, python: Path) -> None:
    bin_directory = target / "bin"
    bin_directory.mkdir(parents=True)
    for name in ("postgres.exe", "initdb.exe", "pg_ctl.exe"):
        shutil.copyfile(source / "bin" / name, bin_directory / name)
    for dll in (source / "bin").glob("*.dll"):
        shutil.copyfile(dll, bin_directory / dll.name)
    for dll in python.glob("vcruntime*.dll"):
        if not (bin_directory / dll.name).exists():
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


def build(stage: Path, wheel: Path, output: Path, postgres: Path, makensis: Path) -> Path:
    runtime = stage / "runtime"
    copy_python(runtime / "python", stage, wheel)
    copy_postgres(postgres, runtime / "postgresql", runtime / "python")
    shutil.copyfile(PACKAGING / "portable_windows.py", stage / "portable_windows.py")
    # 先验证已搬入发行目录的解释器。删减标准库或 DLL 时，打包前即报告缺项。
    subprocess.run(
        [
            str(runtime / "python" / "python.exe"),
            "-c",
            "import ctypes, launcher, alembic, psycopg, digital_life.local_console",
        ],
        env={**os.environ, "PATH": str(Path(os.environ["SystemRoot"]) / "System32")},
        cwd=stage,
        check=True,
    )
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
