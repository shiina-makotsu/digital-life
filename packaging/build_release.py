"""Build one target archive on a native Python 3.12 host."""

import argparse
import hashlib
import json
import os
import platform
import shutil
import stat
import subprocess
import sys
import tempfile
import tomllib
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZIP_STORED, ZipFile, ZipInfo

from build_windows_portable import build as build_portable

ROOT = Path(__file__).resolve().parents[1]
SUPPORTED = {"windows-x86_64", "linux-x86_64", "macos-x86_64", "macos-arm64"}
DESKTOP_EXECUTABLE = {
    "windows": "desktop/Makotsu.exe",
    "linux": "desktop/Makotsu",
    "macos": "desktop/Makotsu.app/Contents/MacOS/Electron",
}


def run_uv(*args: str) -> None:
    subprocess.run(["uv", *args], cwd=ROOT, check=True)


def target_name() -> str:
    os_name = {"Windows": "windows", "Linux": "linux", "Darwin": "macos"}.get(platform.system())
    architecture = {"amd64": "x86_64", "aarch64": "arm64"}.get(
        platform.machine().lower(), platform.machine().lower()
    )
    return f"{os_name}-{architecture}"


def build_intel_mac_dependency(stage: Path, temporary_dir: Path) -> None:
    locked = tomllib.loads((ROOT / "uv.lock").read_text(encoding="utf-8"))
    (cryptography,) = [
        package for package in locked["package"] if package["name"] == "cryptography"
    ]
    source = cryptography["sdist"]
    requirement = f"cryptography=={cryptography['version']}"
    build_lock = temporary_dir / "cryptography-source.lock"
    build_lock.write_text(f"{requirement} --hash={source['hash']}\n", encoding="utf-8")
    wheel_dir = stage / "wheels"
    subprocess.run(
        [
            sys.executable,
            "-m",
            "pip",
            "wheel",
            "--no-deps",
            "--no-binary=cryptography",
            "--require-hashes",
            "-r",
            str(build_lock),
            "--wheel-dir",
            str(wheel_dir),
        ],
        cwd=ROOT,
        check=True,
    )
    (wheel,) = wheel_dir.glob("cryptography-*.whl")
    wheel_hash = hashlib.sha256(wheel.read_bytes()).hexdigest()
    install_lock = stage / "requirements.lock"
    lines = install_lock.read_text(encoding="utf-8").splitlines()
    index = lines.index(requirement + " \\")
    lines.insert(index + 1, f"    --hash=sha256:{wheel_hash} \\")
    install_lock.write_text("\n".join(lines) + "\n", encoding="utf-8")


def archive_release(stage: Path, archive: Path) -> None:
    with ZipFile(archive, "w") as zip_file:
        for path in sorted(stage.rglob("*")):
            mode = path.lstat().st_mode
            entry = ZipInfo(path.relative_to(stage.parent).as_posix())
            entry.create_system = 3
            if stat.S_ISLNK(mode):
                # macOS 的框架使用符号链接，归档时必须保留链接本身。
                entry.external_attr = (stat.S_IFLNK | 0o777) << 16
                zip_file.writestr(entry, os.fsencode(os.readlink(path)))
            elif stat.S_ISREG(mode):
                permissions = 0o755 if path.name == "run.sh" or mode & 0o111 else 0o644
                entry.external_attr = (stat.S_IFREG | permissions) << 16
                entry.compress_type = ZIP_STORED if path.suffix == ".zip" else ZIP_DEFLATED
                with path.open("rb") as source, zip_file.open(entry, "w") as target:
                    shutil.copyfileobj(source, target)


def build_release(
    output: Path,
    expected_target: str | None,
    *,
    postgres: Path | None = None,
    makensis: Path | None = None,
) -> Path:
    if sys.version_info[:2] != (3, 12):
        raise SystemExit("Build with CPython 3.12.")
    target = target_name()
    if target not in SUPPORTED or expected_target not in (None, target):
        raise SystemExit(f"Unsupported or mismatched build target: {target}.")
    if bool(postgres) != bool(makensis) or (postgres and target != "windows-x86_64"):
        raise SystemExit("A Windows portable build requires both PostgreSQL and NSIS.")
    project = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]
    version = project["version"]
    name = f"digital-life-{version}-{target}"
    output.mkdir(parents=True, exist_ok=True)

    with tempfile.TemporaryDirectory(prefix="digital-life-release-") as tmp:
        stage = Path(tmp) / name
        wheel_dir = stage / "wheels"
        wheel_dir.mkdir(parents=True)
        run_uv("build", "--wheel", "--out-dir", str(wheel_dir))
        wheels = list(wheel_dir.glob("*.whl"))
        if len(wheels) != 1:
            raise RuntimeError(f"Expected one application wheel, got {len(wheels)}.")
        wheel = wheels[0]
        run_uv(
            "export",
            "--quiet",
            "--locked",
            "--no-dev",
            "--no-emit-project",
            "--no-header",
            "--no-annotate",
            "--format",
            "requirements.txt",
            "--output-file",
            str(stage / "requirements.lock"),
        )
        if target == "macos-x86_64":
            build_intel_mac_dependency(stage, Path(tmp))
        for source in (
            "LICENSE",
            "alembic.ini",
            "clients/desktop/README.md",
            "config/.env.example",
            "config/channel.example.toml",
            "docs/application-updates.md",
            "docs/blog.md",
            "docs/channel-connectors.md",
            "docs/connection-settings.md",
            "docs/desktop-files.md",
            "docs/desktop-room-review.md",
            "docs/desktop-room.md",
            "docs/dialogue-recall.md",
            "docs/memory-learning.md",
            "docs/next-core-requirements.md",
            "docs/images/application-updates.png",
            "docs/images/bedroom-computer-view.jpg",
            "docs/images/bedroom-day-view.jpg",
            "docs/images/bedroom-dusk-view.jpg",
            "docs/images/bedroom-night-view.jpg",
            "docs/images/bedroom-phone-view.jpg",
            "docs/images/console-desktop.png",
            "docs/images/console-login.png",
            "docs/images/console-room.png",
            "docs/images/console-server.png",
            "docs/images/core-replay-eco.png",
            "docs/images/desktop-file-authorization.png",
            "docs/images/desktop-file-eating.png",
            "docs/images/desktop-pet.png",
            "docs/images/desktop-plugins-default.png",
            "docs/images/desktop-plugins-uninstalled.png",
            "docs/images/imported-room.png",
            "docs/images/memory-review.png",
            "docs/images/onebot-test-archive.png",
            "docs/images/room-game.png",
            "docs/images/scene-editor.png",
            "docs/images/scene-coffee-activity.jpg",
            "docs/images/scene-desktop-exclusive.jpg",
            "docs/images/scene-object-import.jpg",
            "docs/images/social-agenda.png",
            "docs/images/telegram-test-archive.png",
            "docs/images/wallpaper-preview.png",
            "docs/images/windows-wallpaper-sleep.jpg",
            "docs/operations.md",
            "docs/presentation-plugins.md",
            "docs/room-behavior.md",
            "docs/scenes.md",
            "docs/social-agenda.md",
            "docs/web-console.md",
            "docs/windows-wallpaper.md",
            "packaging/RELEASE.md",
            "schemas/channel-diagnostics.v1.schema.json",
            "schemas/openapi.v1.json",
            "schemas/project-baseline.v1.json",
        ):
            dest = stage / source
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(ROOT / source, dest)
        shutil.copytree(
            ROOT / "migrations",
            stage / "migrations",
            ignore=shutil.ignore_patterns("__pycache__", "*.pyc"),
        )
        for source, dest in (
            ("launcher.py", "launcher.py"),
            ("update_manager.py", "update_manager.py"),
            ("RELEASE.md", "README.md"),
            ("run.cmd", "run.cmd") if target.startswith("windows") else ("run.sh", "run.sh"),
        ):
            shutil.copyfile(ROOT / "packaging" / source, stage / dest)
        shutil.copyfile(ROOT / "src/digital_life/update_records.py", stage / "update_records.py")
        subprocess.run(
            [
                sys.executable,
                str(ROOT / "clients" / "desktop" / "package_desktop.py"),
                "--stage",
                str(stage / "desktop"),
            ],
            cwd=ROOT,
            check=True,
        )
        desktop_executable = DESKTOP_EXECUTABLE[target.split("-")[0]]
        if not (stage / desktop_executable).is_file():
            raise RuntimeError("The unified package is missing its native desktop executable.")
        desktop_bundles = {}
        for bundle in sorted((stage / "desktop" / "bundled").glob("*.zip")):
            with bundle.open("rb") as stream:
                desktop_bundles[bundle.stem] = hashlib.file_digest(stream, "sha256").hexdigest()
        metadata = {
            "version": version,
            "target": target,
            "python": "3.12",
            "postgresql": "16",
            "wheel": wheel.name,
            "wheel_sha256": hashlib.sha256(wheel.read_bytes()).hexdigest(),
            "desktop": {"executable": desktop_executable, "bundle_sha256": desktop_bundles},
        }
        (stage / "release.json").write_text(json.dumps(metadata, indent=2) + "\n", encoding="utf-8")
        archive = output / f"{name}.zip"
        archive_release(stage, archive)
        if postgres is not None and makensis is not None:
            build_portable(stage, wheel, output, postgres, makensis)

    with archive.open("rb") as stream:
        digest = hashlib.file_digest(stream, "sha256").hexdigest()
    archive.with_suffix(".zip.sha256").write_text(f"{digest}  {archive.name}\n", encoding="ascii")
    return archive


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", default=ROOT / "dist" / "releases", type=Path)
    parser.add_argument("--expected-target", choices=sorted(SUPPORTED))
    parser.add_argument("--portable-postgres", type=Path)
    parser.add_argument("--makensis", type=Path)
    args = parser.parse_args()
    archive = build_release(
        args.output.resolve(),
        args.expected_target,
        postgres=args.portable_postgres,
        makensis=args.makensis,
    )
    print(f"Built {archive}")


if __name__ == "__main__":
    main()
