"""从锁定的 Electron 分发版组装当前平台的桌面组件。"""

import argparse
import platform
import shutil
import subprocess
import sys
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

ROOT = Path(__file__).resolve().parent
ENTRY_FILES = (
    "entry.js",
    "main.js",
    "console-window.js",
    "console-bootstrap.js",
    "preload.cjs",
    "session.js",
    "chat-session.js",
    "life.js",
    "package.json",
)
PLUGINS = {
    "desktop": (
        "desktop-pet.js",
        "desktop-pet-motion.js",
        "desktop-files.js",
        "desktop-file-permits.js",
        "desktop-file-interactions.js",
        "desktop-files-native.js",
        "desktop-mouse.js",
        "desktop-mouse-native.js",
    ),
    "wallpaper": (
        "wallpaper-plugin.js",
        "wallpaper-controller.js",
        "wallpaper-host.js",
        "wallpaper-renderer.js",
        "windows-wallpaper.js",
    ),
}
TARGETS = {"darwin": "macos", "linux": "linux", "win32": "windows"}


def stage_desktop(build: Path, *, bundled: bool) -> Path:
    architecture = {
        "AMD64": "x86_64",
        "arm64": "arm64",
        "aarch64": "arm64",
        "x86_64": "x86_64",
    }.get(platform.machine())
    if not architecture or sys.platform not in TARGETS:
        raise ValueError(f"Unsupported desktop package target: {sys.platform} {platform.machine()}")
    output = ROOT / "dist"
    electron = ROOT / "node_modules" / "electron"
    distribution = electron / "dist"
    if not distribution.is_dir():
        # 当前 Electron 的 npm 依赖按需下载二进制，npm ci 本身只安装脚本。
        subprocess.run(["node", str(electron / "install.js")], cwd=ROOT, check=True)
    if build.exists():
        shutil.rmtree(build)
    shutil.copytree(distribution, build, symlinks=True)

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
    for directory in ("room", "chat", "desktop-actions"):
        shutil.copytree(ROOT / directory, installed / directory)
    bridges = {}
    if sys.platform == "win32":
        for surface, project in (
            ("wallpaper", "wallpaper/WallpaperBridge"),
            ("desktop", "desktop-files/DesktopFilesBridge"),
        ):
            native = output / "native" / surface
            subprocess.run(
                [
                    "dotnet",
                    "publish",
                    str(ROOT / "native" / (project + ".csproj")),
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
            bridges[surface] = native / (Path(project).name + ".exe")
    if bundled:
        # 两份组件随合包运输。安装副本在签名程序之外，卸载时只删除对应副本。
        bundled_dir = build / "bundled"
        bundled_dir.mkdir()
        for surface, files in PLUGINS.items():
            with ZipFile(bundled_dir / f"{surface}.zip", "w", compression=ZIP_DEFLATED) as archive:
                archive.writestr("package.json", '{"type":"module"}\n')
                for filename in files:
                    archive.write(ROOT / filename, filename)
                if bridge := bridges.get(surface):
                    archive.write(bridge, bridge.name)
    else:
        # 独立暂存目录只供源码窗体验收使用。
        for files in PLUGINS.values():
            for filename in files:
                shutil.copyfile(ROOT / filename, installed / filename)
        for bridge in bridges.values():
            shutil.copyfile(bridge, installed / bridge.name)
    if sys.platform in {"darwin", "linux"}:
        helper_dir = bundle / "Contents/Helpers" if sys.platform == "darwin" else installed
        helper_dir.mkdir(exist_ok=True)
        mouse_helper = helper_dir / "DesktopMouseBridge"
        libraries = ["-framework", "ApplicationServices"] if sys.platform == "darwin" else ["-ldl"]
        subprocess.run(
            [
                "cc",
                "-O2",
                str(ROOT / "native/mouse/DesktopMouseBridge.c"),
                "-o",
                str(mouse_helper),
                *libraries,
            ],
            check=True,
        )
        if sys.platform == "darwin":
            subprocess.run(["codesign", "--force", "--sign", "-", str(mouse_helper)], check=True)
    (resources / "default_app.asar").unlink(missing_ok=True)
    shutil.copyfile(ROOT / "README.md", build / "README.md")
    shutil.copyfile(ROOT.parent.parent / "LICENSE", build / "LICENSE-Digital-Life")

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
    return binary


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--stage", type=Path, help="stage components inside the unified release")
    args = parser.parse_args()
    output = ROOT / "dist"
    binary = stage_desktop(
        args.stage.resolve() if args.stage else output / "desktop-stage" / "Makotsu",
        bundled=bool(args.stage),
    )
    if not args.stage:
        (output / "desktop-binary.txt").write_text(str(binary), encoding="utf-8")
    print(binary)


if __name__ == "__main__":
    main()
