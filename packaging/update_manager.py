"""Prepare updates from the official GitHub Releases channel."""

import hashlib
import json
import os
import posixpath
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import time
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path, PurePosixPath
from threading import Event
from urllib.error import HTTPError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener
from zipfile import BadZipFile, ZipFile

if sys.flags.isolated:
    # 便携解释器只加载自身标准库。更新器的同包记录模块随程序目录定位。
    sys.path.insert(0, str(Path(__file__).resolve().parent))

from update_records import read_record, update_policy, version_key, write_record

REPOSITORY = "shiina-makotsu/digital-life"
LATEST = f"https://api.github.com/repos/{REPOSITORY}/releases/latest"
ASSET_ORIGIN = f"https://github.com/{REPOSITORY}/releases/download"
ASSET_HOSTS = {
    "github.com",
    "release-assets.githubusercontent.com",
    "objects.githubusercontent.com",
}
CHECK_INTERVAL = 6 * 60 * 60
MAX_ARCHIVE = 768 * 1024 * 1024
DEVICE_NAME = re.compile(r"(?:CON|PRN|AUX|NUL|COM[1-9]|LPT[1-9])\Z", re.IGNORECASE)


class AssetRedirect(HTTPRedirectHandler):
    def redirect_request(self, request, fp, code, msg, headers, newurl):
        url = urlsplit(newurl)
        if url.scheme != "https" or url.netloc not in ASSET_HOSTS:
            return None
        return super().redirect_request(request, fp, code, msg, headers, newurl)


class UpdateError(Exception):
    pass


@dataclass(frozen=True)
class Package:
    version: str
    target: str
    filename: str
    size: int
    sha256: str


def find_update(current: dict, get=build_opener(AssetRedirect()).open) -> Package | None:
    request = Request(
        LATEST,
        headers={"Accept": "application/vnd.github+json", "User-Agent": "Digital-Life-Updater"},
    )
    try:
        with get(request, timeout=12) as response:
            release = json.loads(response.read(1024 * 1024))
    except HTTPError as error:
        if error.code == 404:
            return None
        raise
    tag = release.get("tag_name", "")
    version = tag[1:] if isinstance(tag, str) and tag.startswith("v") else ""
    if (
        release.get("draft")
        or release.get("prerelease")
        or version_key(version) <= version_key(current["version"])
    ):
        return None
    suffix = "-portable.exe" if current.get("portable") else ".zip"
    filename = f"digital-life-{version}-{current['target']}{suffix}"
    assets = [
        asset
        for asset in release["assets"]
        if asset.get("name") == filename and asset.get("state") == "uploaded"
    ]
    if len(assets) != 1:
        raise UpdateError("platform_package_unavailable")
    asset = assets[0]
    size, digest = asset.get("size"), asset.get("digest")
    if (
        type(size) is not int
        or not 0 < size <= MAX_ARCHIVE
        or not isinstance(digest, str)
        or not re.fullmatch(r"sha256:[0-9a-f]{64}", digest)
    ):
        raise UpdateError("package_checksum_unavailable")
    return Package(version, current["target"], filename, size, digest.removeprefix("sha256:"))


def download(
    package: Package, destination: Path, stop: Event, get=build_opener(AssetRedirect()).open
) -> None:
    url = f"{ASSET_ORIGIN}/v{package.version}/{package.filename}"
    request = Request(url, headers={"User-Agent": "Digital-Life-Updater"})
    digest = hashlib.sha256()
    size = 0
    with get(request, timeout=20) as response, destination.open("wb") as output:
        while chunk := response.read(1024 * 1024):
            if stop.is_set():
                raise UpdateError("update_interrupted")
            size += len(chunk)
            if size > package.size:
                raise UpdateError("package_checksum_mismatch")
            digest.update(chunk)
            output.write(chunk)
    if size != package.size or digest.hexdigest() != package.sha256:
        raise UpdateError("package_checksum_mismatch")


def unzip_package(archive: Path, destination: Path, name: str) -> Path:
    entries = {}
    links = {}
    folded = set()
    with ZipFile(archive) as zipped:
        if sum(member.file_size for member in zipped.infolist()) > 3 * MAX_ARCHIVE:
            raise UpdateError("invalid_update_archive")
        for member in zipped.infolist():
            key = member.filename.rstrip("/")
            parts = key.split("/")
            if (
                parts[0] != name
                or any(
                    part in {"", ".", ".."}
                    or any(c in part for c in "\\:\0")
                    or part != part.rstrip(". ")
                    or DEVICE_NAME.fullmatch(part.split(".")[0])
                    for part in parts
                )
                or key.casefold() in folded
            ):
                raise UpdateError("invalid_update_archive")
            folded.add(key.casefold())
            entries[key] = member
            mode = member.external_attr >> 16
            if stat.S_ISLNK(mode):
                if os.name == "nt" or member.file_size > 1024:
                    raise UpdateError("invalid_update_archive")
                target = os.fsdecode(zipped.read(member))
                normalized = posixpath.normpath(posixpath.join(posixpath.dirname(key), target))
                if not normalized.startswith(name + "/") or any(c in target for c in "\\:\0"):
                    raise UpdateError("invalid_update_archive")
                links[key] = target
            elif stat.S_IFMT(mode) not in (0, stat.S_IFREG, stat.S_IFDIR):
                raise UpdateError("invalid_update_archive")
        # 先写普通文件，最后创建相对符号链接，保留 macOS 签名包内的框架布局。
        link_names = {name.casefold() for name in links}
        for key, member in entries.items():
            path = PurePosixPath(key)
            if any(str(parent).casefold() in link_names for parent in path.parents):
                raise UpdateError("invalid_update_archive")
            if key in links:
                continue
            output = destination.joinpath(*path.parts)
            if member.is_dir():
                output.mkdir(parents=True, exist_ok=True)
                continue
            output.parent.mkdir(parents=True, exist_ok=True)
            with zipped.open(member) as source, output.open("xb") as target:
                shutil.copyfileobj(source, target)
            if member.external_attr >> 16 & 0o111:
                output.chmod(0o755)
        for key, target in links.items():
            link = destination / key
            link.parent.mkdir(parents=True, exist_ok=True)
            link.symlink_to(target)
    try:
        root = (destination / name).resolve()
        if any(not (destination / key).resolve().is_relative_to(root) for key in links):
            raise UpdateError("invalid_update_archive")
    except RuntimeError as error:
        raise UpdateError("invalid_update_archive") from error
    return destination / name


def release_directory(directory: Path, version: str, target: str) -> Path:
    if not version_key(version):
        raise UpdateError("invalid_release_version")
    return directory / "versions" / f"digital-life-{version}-{target}"


def boot_version(directory: Path, current: dict, *, starting: bool) -> Path | None:
    active = read_record(directory / "active.json").get("version")
    pending = read_record(directory / "prepared.json")
    versions = [active]
    if starting and (not pending.get("automatic") or update_policy(directory)["automatic_update"]):
        versions.append(pending.get("version"))
    version = max(versions, key=version_key)
    if version_key(version) <= version_key(current["version"]):
        return None
    path = release_directory(directory, version, current["target"])
    if (
        (path / "release.json").is_file()
        and (path / "launcher.py").is_file()
        and (path / ".venv").is_dir()
    ):
        return path
    return None


def boot_portable(directory: Path, current: dict) -> Path | None:
    active = read_record(directory / "active.json").get("version")
    pending = read_record(directory / "prepared.json")
    versions = [active]
    if not pending.get("automatic") or update_policy(directory)["automatic_update"]:
        versions.append(pending.get("version"))
    version = max(versions, key=version_key)
    if version_key(version) <= version_key(current["version"]):
        return None
    target = current["target"]
    location = release_directory(directory, version, target)
    program = location / f"digital-life-{version}-{target}-portable.exe"
    record = read_record(location / "portable.json")
    if not program.is_file() or program.stat().st_size != record.get("size"):
        return None
    with program.open("rb") as stream:
        if hashlib.file_digest(stream, "sha256").hexdigest() != record.get("sha256"):
            return None
    return program


def install_candidate(candidate: Path, stop: Event) -> None:
    # 依赖安装留在最终版本目录，虚拟环境中的脚本路径保持有效。
    with subprocess.Popen(
        [sys.executable, str(candidate / "launcher.py"), "install"], cwd=candidate
    ) as process:
        while process.poll() is None:
            if stop.wait(0.25):
                process.terminate()
                raise UpdateError("update_interrupted")
        if process.returncode:
            raise UpdateError("dependency_install_failed")


def prepare(directory: Path, package: Package, stop: Event, *, automatic: bool) -> None:
    if package.filename.endswith("-portable.exe"):
        candidate = release_directory(directory, package.version, package.target)
        candidate.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(prefix="portable-update-", dir=candidate) as work:
            downloaded = Path(work) / package.filename
            download(package, downloaded, stop)
            if stop.is_set():
                raise UpdateError("update_interrupted")
            downloaded.replace(candidate / package.filename)
        write_record(candidate / "portable.json", {"size": package.size, "sha256": package.sha256})
        write_record(
            directory / "prepared.json", {"version": package.version, "automatic": automatic}
        )
        return
    candidate = release_directory(directory, package.version, package.target)
    metadata = read_record(directory / "prepared.json")
    if metadata.get("version") != package.version or not (candidate / ".venv").is_dir():
        candidate.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(prefix="download-", dir=directory) as work:
            temporary = Path(work)
            download(package, temporary / "release.zip", stop)
            stage = unzip_package(temporary / "release.zip", temporary, candidate.name)
            release = read_record(stage / "release.json")
            if (release.get("version"), release.get("target")) != (package.version, package.target):
                raise UpdateError("package_target_mismatch")
            if (
                not (stage / "launcher.py").is_file()
                or not (stage / release["desktop"]["executable"]).is_file()
            ):
                raise UpdateError("invalid_update_archive")
            if stop.is_set():
                raise UpdateError("update_interrupted")
            if candidate.exists():
                shutil.rmtree(candidate)
            stage.replace(candidate)
            install_candidate(candidate, stop)
    # 写入准备记录是唯一的切换入口，失败或中断时不会改动当前版本。
    write_record(directory / "prepared.json", {"version": package.version, "automatic": automatic})


def monitor(directory: Path, current: dict, stop: Event) -> None:
    deadline = time.monotonic() + 8
    while not stop.wait(0.5):
        try:
            policy = update_policy(directory)
            manual = None
            for action in ("download", "check"):
                try:
                    (directory / f"request-{action}").unlink()
                except FileNotFoundError:
                    continue
                manual = manual or action
            if manual is None and (not policy["automatic_check"] or time.monotonic() < deadline):
                continue
            deadline = time.monotonic() + CHECK_INTERVAL
            report = {"state": "checking"}
            write_record(directory / "status.json", report)
            update = find_update(current)
            report["checked_at"] = datetime.now(UTC).isoformat()
            report["state"] = "up_to_date"
            if update:
                report.update(state="available", available_version=update.version)
                latest = update_policy(directory)
                automatic = (
                    manual is None and latest["automatic_check"] and latest["automatic_update"]
                )
                if manual == "download" or automatic:
                    report["state"] = "downloading"
                    write_record(directory / "status.json", report)
                    prepare(directory, update, stop, automatic=automatic)
                    report["state"] = "ready"
            write_record(directory / "status.json", report)
        except (OSError, ValueError, KeyError, TypeError, BadZipFile, UpdateError) as error:
            if stop.is_set():
                return
            code = str(error) if isinstance(error, UpdateError) else "release_service_unavailable"
            try:
                write_record(directory / "status.json", {"state": "error", "error": code})
            except OSError:
                # 无法写目录时保持角色运行，由下一轮检查重新尝试。
                pass
            deadline = time.monotonic() + 1800


def monitor_exclusively(directory: Path, current: dict, stop: Event) -> None:
    directory.mkdir(parents=True, exist_ok=True)
    with (directory / "update.lock").open("a+b") as lock:
        # 同一安装目录只运行一个更新器。系统会在进程退出时释放锁。
        try:
            if os.name == "nt":
                import msvcrt

                if lock.tell() == 0:
                    lock.write(b"\0")
                    lock.flush()
                lock.seek(0)
                msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl

                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            return
        monitor(directory, current, stop)


if __name__ == "__main__":
    from threading import Thread

    stopped = Event()

    def wait_for_launcher() -> None:
        try:
            os.read(sys.stdin.fileno(), 1)
        finally:
            stopped.set()

    Thread(target=wait_for_launcher, daemon=True).start()
    monitor_exclusively(Path(sys.argv[1]), read_record(Path(sys.argv[2])), stopped)
