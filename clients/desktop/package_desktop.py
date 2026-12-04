"""从 npm 锁定的 Electron 分发版组装当前操作系统的候选包。"""

import hashlib
import json
import platform
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
ENTRY_FILES = (
    "main.js",
    "preload.cjs",
    "session.js",
    "chat-session.js",
    "life.js",
    "package.json",
    "wallpaper-controller.js",
    "wallpaper-host.js",
    "wallpaper-renderer.js",
    "windows-wallpaper.js",
)
TARGETS = {"darwin": "macos", "linux": "linux", "win32": "windows"}


def package() -> None:
    version = json.loads((ROOT / "package.json").read_text(encoding="utf-8"))["version"]
    architecture = {
        "AMD64": "x86_64",
        "arm64": "arm64",
        "aarch64": "arm64",
        "x86_64": "x86_64",
    }.get(platform.machine())
    if not architecture or sys.platform not in TARGETS:
        raise ValueError(f"Unsupported desktop package target: {sys.platform} {platform.machine()}")
    output = ROOT / "dist"
    name = f"Makotsu-desktop-{version}-{TARGETS[sys.platform]}-{architecture}"
    build = output / "desktop-stage" / name
    if build.exists():
        shutil.rmtree(build)
    shutil.copytree(ROOT / "node_modules/electron/dist", build, symlinks=True)

    bundle = build / "Electron.app"
    if sys.platform == "darwin":
        target = build / "Makotsu.app"
        bundle.rename(target)
        bundle = target
        resources = bundle / "Contents/Resources"
        binary = bundle / "Contents/MacOS/Electron"
    else:
        resources = build / "resources"
        binary = build / ("Makotsu.exe" if sys.platform == "win32" else "Makotsu")
        (build / ("electron.exe" if sys.platform == "win32" else "electron")).rename(binary)

    installed = resources / "app"
    installed.mkdir()
    for name_in_app in ENTRY_FILES:
        shutil.copyfile(ROOT / name_in_app, installed / name_in_app)
    for directory in ("room", "chat"):
        shutil.copytree(ROOT / directory, installed / directory)
    if sys.platform == "win32":
        native = output / "native"
        subprocess.run(
            [
                "dotnet",
                "publish",
                str(ROOT / "native/wallpaper/WallpaperBridge.csproj"),
                "-c",
                "Release",
                "-r",
                "win-x64" if architecture == "x86_64" else "win-arm64",
                "--self-contained",
                "true",
                "-p:PublishSingleFile=true",
                "-p:IncludeNativeLibrariesForSelfExtract=true",
                "-p:EnableCompressionInSingleFile=true",
                "-p:DebugType=None",
                "-o",
                str(native),
            ],
            check=True,
        )
        shutil.copyfile(native / "WallpaperBridge.exe", installed / "WallpaperBridge.exe")
    (resources / "default_app.asar").unlink(missing_ok=True)
    shutil.copyfile(ROOT / "README.md", build / "README.md")
    shutil.copyfile(ROOT.parent.parent / "LICENSE", build / "LICENSE-Digital-Life")

    folder = output / "packages"
    folder.mkdir(parents=True, exist_ok=True)
    archive_path = folder / (name + (".tar.gz" if sys.platform == "linux" else ".zip"))
    if sys.platform == "darwin":
        subprocess.run(
            [
                "plutil",
                "-replace",
                "CFBundleName",
                "-string",
                "Makotsu",
                str(bundle / "Contents/Info.plist"),
            ],
            check=True,
        )
        subprocess.run(["codesign", "--force", "--deep", "--sign", "-", str(bundle)], check=True)
        subprocess.run(
            [
                "ditto",
                "-c",
                "-k",
                "--sequesterRsrc",
                "--keepParent",
                str(build),
                str(archive_path),
            ],
            check=True,
        )
    else:
        archive = "zip" if sys.platform == "win32" else "gztar"
        shutil.make_archive(str(folder / name), archive, root_dir=build.parent, base_dir=build.name)
    with archive_path.open("rb") as stream:
        digest = hashlib.file_digest(stream, "sha256").hexdigest()
    archive_path.with_name(archive_path.name + ".sha256").write_text(
        f"{digest}  {archive_path.name}\n", encoding="ascii"
    )
    (output / "desktop-binary.txt").write_text(str(binary), encoding="utf-8")
    print(name)


if __name__ == "__main__":
    package()
