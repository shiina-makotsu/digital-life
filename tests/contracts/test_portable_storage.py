from pathlib import Path

import pytest

from digital_life.portable_storage import PortableStorage, StorageError


def seed_data(folder: Path) -> None:
    for name, value in {
        ".env": "DL_PROFILE=local_fixture",
        "postgres-password": "test-password",
        "postgres16/PG_VERSION": "16",
        "postgres16/base/character-data": "人设和记忆",
        "channels/polling.json": "{}",
        "desktop/runtime/desktop.json": "{}",
        "console/ready.json": "{}",
    }.items():
        file = folder / name
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text(value, encoding="utf-8")


def test_switch_to_verified_copy_and_keep_original(tmp_path):
    storage = PortableStorage(tmp_path / "app-home")
    source = storage.current()
    target = tmp_path / "角色 资料"
    target.mkdir()
    seed_data(source)

    def verify(folder):
        assert folder == target
        assert storage.current() == source
        for name in (".env", "postgres16/base/character-data", "channels/polling.json"):
            assert (folder / name).read_bytes() == (source / name).read_bytes()
        assert not (folder / "console").exists()
        assert not (folder / "desktop/runtime").exists()

    storage.request(str(target))
    with pytest.raises(StorageError, match="storage_move_pending"):
        storage.request(str(tmp_path / "another"))
    assert storage.apply_pending(protect=lambda _: None, verify=verify) == target
    reopened = PortableStorage(storage.home)
    assert reopened.current() == target
    assert reopened.status()["move"]["status"] == "done"
    assert (source / "postgres16/base/character-data").is_file()


def test_reject_overwrite_and_continue_on_failed_verification(tmp_path):
    storage = PortableStorage(tmp_path / "app-home")
    source = storage.current()
    seed_data(source)
    with pytest.raises(StorageError, match="storage_path_overlap"):
        storage.request(str(source / "nested"))
    occupied = tmp_path / "existing"
    occupied.mkdir()
    (occupied / "user.txt").write_text("keep this", encoding="utf-8")
    with pytest.raises(StorageError, match="storage_destination_not_empty"):
        storage.request(str(occupied))
    assert (occupied / "user.txt").read_text(encoding="utf-8") == "keep this"

    def verify(_folder):
        raise StorageError("storage_database_unreadable")

    target = tmp_path / "new"
    storage.request(str(target))
    assert storage.apply_pending(protect=lambda _: None, verify=verify) == source
    assert storage.current() == source
    assert storage.status()["move"]["error"] == "storage_database_unreadable"
    assert not storage.pending()


def test_migration_does_not_copy_a_running_cluster(tmp_path):
    storage = PortableStorage(tmp_path / "app-home")
    source = storage.current()
    seed_data(source)
    (source / "postgres16/postmaster.pid").touch()
    target = tmp_path / "new"
    storage.request(str(target))
    assert storage.apply_pending(protect=lambda _: None, verify=lambda _: None) == source
    assert storage.status()["move"]["error"] == "storage_database_running"
    assert not target.exists()
