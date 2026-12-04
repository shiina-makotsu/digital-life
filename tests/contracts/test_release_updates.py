import hashlib
import importlib
import io
import json
import stat
from pathlib import Path
from threading import Event
from zipfile import ZipFile, ZipInfo

import pytest

from digital_life.update_records import write_record

ROOT = Path(__file__).resolve().parents[2]
INFO = {"version": "0.4.0", "target": "linux-x86_64"}
NEXT = "digital-life-0.4.1-linux-x86_64"


@pytest.fixture
def manager(monkeypatch):
    monkeypatch.syspath_prepend(str(ROOT / "packaging"))
    monkeypatch.syspath_prepend(str(ROOT / "src" / "digital_life"))
    return importlib.import_module("update_manager")


def release_bytes():
    raw = io.BytesIO()
    with ZipFile(raw, "w") as archive:
        archive.writestr(f"{NEXT}/launcher.py", "test fixture")
        archive.writestr(
            f"{NEXT}/release.json",
            json.dumps({**INFO, "version": "0.4.1", "desktop": {"executable": "desktop/Makotsu"}}),
        )
        entry = ZipInfo(f"{NEXT}/desktop/Makotsu")
        entry.create_system = 3
        entry.external_attr = (stat.S_IFREG | 0o755) << 16
        archive.writestr(entry, "test fixture")
    return raw.getvalue()


def test_launcher_recovers_denied_pet_after_an_unobserved_disable_enable(
    manager, tmp_path, monkeypatch
):
    launcher = importlib.import_module("launcher")
    monkeypatch.setattr(launcher, "DESKTOP_RUNTIME", tmp_path)
    monkeypatch.setattr(launcher, "sync_payload", lambda *_: tmp_path)
    spawned = []
    finished = []

    class Child:
        def poll(self):
            return None

    def spawn(*_args):
        child = Child()
        spawned.append(child)
        return child

    monkeypatch.setattr(launcher, "spawn", spawn)
    monkeypatch.setattr(launcher, "finish", lambda child, **_: finished.append(child))
    plugin = {
        "enabled": True,
        "installed": True,
        "connection_revision": 1,
        "manifest": {"plugin_id": "builtin.desktop-pet"},
    }
    listing = {"desktop": {"enabled": True, "connection_revision": 1}, "plugins": [plugin]}
    info = {"version": "0.11.0", "desktop": {"executable": "desktop/Makotsu"}}
    running, revisions = {}, {}

    def reconcile():
        launcher.sync_desktop(
            info,
            listing,
            {"DL_DESKTOP_PET_TOKEN": "fixture"},
            "http://127.0.0.1:8765",
            False,
            running,
            revisions,
        )

    reconcile()
    first = running["desktop"]
    write_record(tmp_path / "desktop.json", {"state": "denied"})
    reconcile()
    assert running["desktop"] is first and not finished
    plugin["connection_revision"] = 3
    reconcile()
    assert finished == [first] and len(spawned) == 2 and running["desktop"] is spawned[-1]


def test_verified_platform_update_stages_and_respects_independent_policy(
    manager, tmp_path, monkeypatch
):
    blob = release_bytes()
    metadata = {
        "tag_name": "v0.4.1",
        "assets": [
            {
                "name": NEXT + ".zip",
                "state": "uploaded",
                "size": len(blob),
                "digest": "sha256:" + hashlib.sha256(blob).hexdigest(),
            }
        ],
    }
    package = manager.find_update(
        INFO, get=lambda *args, **kwargs: io.BytesIO(json.dumps(metadata).encode())
    )
    assert package is not None and package.version == "0.4.1"
    verify_download = manager.download
    monkeypatch.setattr(
        manager,
        "download",
        lambda pkg, path, stop: verify_download(
            pkg,
            path,
            stop,
            get=lambda *args, **kwargs: io.BytesIO(blob),
        ),
    )
    monkeypatch.setattr(manager, "install_candidate", lambda path, stop: (path / ".venv").mkdir())
    manager.prepare(tmp_path, package, Event(), automatic=True)
    assert manager.boot_version(tmp_path, INFO, starting=False) is None
    candidate = manager.boot_version(tmp_path, INFO, starting=True)
    assert candidate and candidate.name == NEXT
    assert (candidate / "desktop/Makotsu").stat().st_mode & stat.S_IXUSR
    write_record(tmp_path / "policy.json", {"automatic_check": True, "automatic_update": False})
    assert manager.boot_version(tmp_path, INFO, starting=True) is None
    manager.prepare(tmp_path, package, Event(), automatic=False)
    assert manager.boot_version(tmp_path, INFO, starting=True) == candidate


def test_bad_checksum_and_invalid_archive_cannot_select_a_new_version(
    manager, tmp_path, monkeypatch
):
    blob = release_bytes()
    package = manager.Package("0.4.1", INFO["target"], NEXT + ".zip", len(blob), "0" * 64)
    verify_download = manager.download
    monkeypatch.setattr(
        manager,
        "download",
        lambda pkg, path, stop: verify_download(
            pkg,
            path,
            stop,
            get=lambda *args, **kwargs: io.BytesIO(blob),
        ),
    )
    with pytest.raises(manager.UpdateError, match="package_checksum_mismatch"):
        manager.prepare(tmp_path, package, Event(), automatic=True)
    assert not (tmp_path / "prepared.json").exists()
    archive = tmp_path / "invalid.zip"
    with ZipFile(archive, "w") as zipped:
        zipped.writestr(f"{NEXT}/../outside", "unexpected path")
    with pytest.raises(manager.UpdateError, match="invalid_update_archive"):
        manager.unzip_package(archive, tmp_path / "extract", NEXT)
    assert not (tmp_path / "extract/outside").exists()


def test_portable_updates_use_the_verified_executable(manager, tmp_path, monkeypatch):
    info = {"version": "0.4.0", "target": "windows-x86_64", "portable": True}
    name = "digital-life-0.4.1-windows-x86_64-portable.exe"
    blob = b"MZ portable fixture"
    metadata = {
        "tag_name": "v0.4.1",
        "assets": [
            {
                "name": name,
                "state": "uploaded",
                "size": len(blob),
                "digest": "sha256:" + hashlib.sha256(blob).hexdigest(),
            },
        ],
    }
    package = manager.find_update(
        info, get=lambda *args, **kwargs: io.BytesIO(json.dumps(metadata).encode())
    )
    assert package.filename == name
    verified = manager.download
    monkeypatch.setattr(
        manager,
        "download",
        lambda pkg, path, stop: verified(
            pkg,
            path,
            stop,
            get=lambda *args, **kwargs: io.BytesIO(blob),
        ),
    )
    manager.prepare(tmp_path, package, Event(), automatic=True)
    exe = manager.boot_portable(tmp_path, info)
    assert exe and exe.read_bytes() == blob
    write_record(tmp_path / "policy.json", {"automatic_check": True, "automatic_update": False})
    assert manager.boot_portable(tmp_path, info) is None
    manager.prepare(tmp_path, package, Event(), automatic=False)
    assert manager.boot_portable(tmp_path, info) == exe
    exe.write_bytes(b"?" * len(blob))
    assert manager.boot_portable(tmp_path, info) is None
