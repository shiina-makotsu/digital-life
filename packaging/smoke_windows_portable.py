"""从空白应用目录运行 Windows EXE，并验证原生窗口与角色资料。"""

import ctypes
import hashlib
import http.cookiejar
import json
import os
import shutil
import socket
import struct
import subprocess
import tempfile
import time
from base64 import b64encode
from ctypes import wintypes
from pathlib import Path
from urllib.error import URLError
from urllib.request import HTTPCookieProcessor, ProxyHandler, Request, build_opener
from xml.etree import ElementTree

ROOT = Path(__file__).resolve().parents[1]


def verify_exe_resources(path: Path) -> None:
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.LoadLibraryExW.argtypes = (wintypes.LPCWSTR, wintypes.HANDLE, wintypes.DWORD)
    kernel.LoadLibraryExW.restype = wintypes.HANDLE
    kernel.FindResourceW.argtypes = (wintypes.HANDLE, ctypes.c_void_p, ctypes.c_void_p)
    kernel.FindResourceW.restype = wintypes.HANDLE
    kernel.SizeofResource.argtypes = (wintypes.HANDLE, wintypes.HANDLE)
    kernel.SizeofResource.restype = wintypes.DWORD
    kernel.LoadResource.argtypes = (wintypes.HANDLE, wintypes.HANDLE)
    kernel.LoadResource.restype = wintypes.HANDLE
    kernel.LockResource.argtypes = (wintypes.HANDLE,)
    kernel.LockResource.restype = ctypes.c_void_p
    kernel.FreeLibrary.argtypes = (wintypes.HANDLE,)
    # LOAD_LIBRARY_AS_IMAGE_RESOURCE | LOAD_LIBRARY_AS_DATAFILE，不执行 EXE。
    module = kernel.LoadLibraryExW(str(path), None, 0x22)
    if not module:
        raise ctypes.WinError(ctypes.get_last_error())

    def resource(kind: int, identifier: int) -> bytes:
        item = kernel.FindResourceW(module, identifier, kind)
        assert item, (kind, identifier)
        size = kernel.SizeofResource(module, item)
        pointer = kernel.LockResource(kernel.LoadResource(module, item))
        assert size and pointer, (kind, identifier)
        return ctypes.string_at(pointer, size)

    try:
        manifest = ElementTree.fromstring(resource(24, 1))
        level = next(
            node for node in manifest.iter() if node.tag.endswith("}requestedExecutionLevel")
        )
        assert level.get("level") == "asInvoker" and level.get("uiAccess") == "false"
        assert "数字生命便携版".encode("utf-16le") in resource(16, 1)
        packaged = resource(14, 103)  # NSIS 的主图标组。
        original = (ROOT / "packaging" / "digital-life.ico").read_bytes()
        _, _, count = struct.unpack_from("<HHH", original)
        assert struct.unpack_from("<HHH", packaged) == (0, 1, count)
        expected = {}
        for index in range(count):
            width, height, _, _, _, _, size, offset = struct.unpack_from(
                "<BBBBHHII", original, 6 + 16 * index
            )
            expected[width, height] = original[offset : offset + size]
        for index in range(count):
            width, height, _, _, _, _, _, identifier = struct.unpack_from(
                "<BBBBHHIH", packaged, 6 + 14 * index
            )
            assert resource(3, identifier) == expected.pop((width, height))
        assert not expected
    finally:
        kernel.FreeLibrary(module)


def remove_fixture_short_name(path: Path) -> None:
    """仅修改本次烟雾测试新建的目录。"""
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    short_path = kernel.GetShortPathNameW
    short_path.argtypes = (wintypes.LPCWSTR, wintypes.LPWSTR, wintypes.DWORD)
    short_path.restype = wintypes.DWORD
    buffer = ctypes.create_unicode_buffer(1024)
    size = short_path(str(path), buffer, len(buffer))
    if size == 0 or (size < len(buffer) and not buffer.value.isascii()):
        return
    open_directory = kernel.CreateFileW
    open_directory.argtypes = (
        wintypes.LPCWSTR,
        wintypes.DWORD,
        wintypes.DWORD,
        ctypes.c_void_p,
        wintypes.DWORD,
        wintypes.DWORD,
        wintypes.HANDLE,
    )
    open_directory.restype = wintypes.HANDLE
    remove_short_name = kernel.SetFileShortNameW
    remove_short_name.argtypes = (wintypes.HANDLE, wintypes.LPCWSTR)
    remove_short_name.restype = wintypes.BOOL
    kernel.CloseHandle.argtypes = (wintypes.HANDLE,)
    # DELETE | share read/write/delete | OPEN_EXISTING | FILE_FLAG_BACKUP_SEMANTICS
    handle = open_directory(str(path), 0x10000, 7, None, 3, 0x02000000, None)
    if handle == ctypes.c_void_p(-1).value:
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        if not remove_short_name(handle, ""):
            raise ctypes.WinError(ctypes.get_last_error())
    finally:
        kernel.CloseHandle(handle)
    size = short_path(str(path), buffer, len(buffer))
    assert size == 0 or (size < len(buffer) and not buffer.value.isascii()), buffer.value


def clean_environment(local_app_data: Path) -> dict[str, str]:
    local_app_data.mkdir()
    environment = {
        key: value
        for key, value in os.environ.items()
        if not key.startswith(("DL_", "DIGITAL_LIFE_", "PYTHON", "PG", "VIRTUAL_ENV"))
    }
    return {
        **environment,
        "LOCALAPPDATA": str(local_app_data),
        "PATH": str(Path(os.environ["SystemRoot"]) / "System32"),
        "DIGITAL_LIFE_PORTABLE_NO_BROWSER": "1",
    }


def wait_for(check, description, seconds=120):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        try:
            result = check()
            if result:
                return result
        except (URLError, OSError, ValueError):
            pass
        time.sleep(0.5)
    raise AssertionError(description)


def visible_window_reader(process_id: int):
    user = ctypes.WinDLL("user32", use_last_error=True)
    enum_callback = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    user.EnumWindows.argtypes = (enum_callback, wintypes.LPARAM)
    user.GetWindowThreadProcessId.argtypes = (wintypes.HWND, ctypes.POINTER(wintypes.DWORD))
    user.IsWindowVisible.argtypes = (wintypes.HWND,)
    user.GetWindowTextW.argtypes = (wintypes.HWND, wintypes.LPWSTR, ctypes.c_int)

    def read():
        visible = False

        @enum_callback
        def inspect_window(window, _):
            nonlocal visible
            owner = wintypes.DWORD()
            user.GetWindowThreadProcessId(window, ctypes.byref(owner))
            if owner.value == process_id and user.IsWindowVisible(window):
                title = ctypes.create_unicode_buffer(64)
                user.GetWindowTextW(window, title, len(title))
                visible = title.value.startswith("数字生命")
            return not visible

        user.EnumWindows(inspect_window, 0)
        return visible

    return read


def verify_early_navigation(payload: Path, home: Path, environment: dict[str, str]) -> None:
    boot = home / "console-0-0"
    boot.mkdir(parents=True)
    executable = payload / "desktop" / "Makotsu.exe"
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        port = listener.getsockname()[1]
    with subprocess.Popen(
        [
            str(executable),
            f"--remote-debugging-port={port}",
            "--remote-debugging-address=127.0.0.1",
        ],
        cwd=executable.parent,
        env={
            **environment,
            "DL_DESKTOP_SURFACE": "console",
            "DL_PORTABLE_HOME": str(home),
            "DL_PORTABLE_BOOTSTRAP_DIR": str(boot),
        },
    ) as process:
        try:
            wait_for(lambda: (boot / "window-started.json").is_file(), "UI-only launch failed", 25)
            subprocess.run(
                ["node", str(ROOT / "packaging" / "smoke_portable_console.mjs"), str(port)],
                check=True,
                timeout=22,
            )
            assert not (boot / "core-files").exists()
        finally:
            (boot / "stop").touch()
            try:
                process.wait(timeout=10)
            except subprocess.TimeoutExpired:
                process.kill()
                raise


def print_startup_logs(data: Path) -> None:
    for name in ("startup.log", "postgres-commands.log", "postgres.log"):
        file = data / name
        if file.is_file():
            tail = file.read_text(encoding="utf-8", errors="replace")[-7000:]
            print(
                f"{name}:\n" + tail.encode("ascii", "backslashreplace").decode("ascii"), flush=True
            )


def open_console(
    python: Path,
    home: Path,
    data: Path,
    origin: str,
    step: str,
    acceptance: Path,
    *,
    storage_page: bool = False,
) -> None:
    edge = next(
        (
            Path(os.environ.get(variable, "")) / "Microsoft/Edge/Application/msedge.exe"
            for variable in ("ProgramFiles(x86)", "ProgramFiles")
            if (
                Path(os.environ.get(variable, "")) / "Microsoft/Edge/Application/msedge.exe"
            ).is_file()
        ),
        None,
    )
    if edge is None:
        raise AssertionError("Microsoft Edge is required on the Windows screenshot runner.")
    url = subprocess.check_output(
        [
            str(python),
            "-c",
            "import sys; from pathlib import Path; from digital_life.local_console import login_url; "
            "print(login_url(sys.argv[1], Path(sys.argv[2]), storage_page=sys.argv[3] == '1'))",
            origin,
            str(data / "console"),
            str(int(storage_page)),
        ],
        text=True,
    ).strip()
    screenshot = acceptance / (step + ".png")
    result = subprocess.run(
        [
            str(edge),
            "--headless=new",
            "--disable-gpu",
            "--no-first-run",
            f"--user-data-dir={home / 'browser'}",
            "--window-size=1280,900",
            "--virtual-time-budget=9000",
            f"--screenshot={screenshot}",
            url,
        ],
        capture_output=True,
        timeout=50,
    )
    if result.returncode or not screenshot.is_file() or screenshot.stat().st_size < 10_000:
        raise AssertionError("The Windows runner did not capture the console.")


def main() -> None:
    (artifact,) = (ROOT / "dist" / "releases").glob("*-windows-x86_64-portable.exe")
    acceptance = ROOT / "dist" / "windows-portable-acceptance"
    acceptance.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="数字生命 portable ") as work:
        profile = Path(work).resolve()
        remove_fixture_short_name(profile)
        print("Testing the portable EXE under a Unicode directory without an ASCII short name.")
        home = profile / "数字生命"
        home.mkdir()
        program = home / artifact.name
        shutil.copyfile(artifact, program)
        assert list(home.iterdir()) == [program]
        verify_exe_resources(program)
        data = home / "data"
        original = data
        destination = profile / "新角色资料 Makotsu"
        local_app_data = profile / "isolated-local-app-data"
        environment = clean_environment(local_app_data)
        existing_drives = {drive.upper() for drive in os.listdrives()}
        startup_times = {}
        app_pages = {"/console", "/console/overview"}
        version = artifact.name.removeprefix("digital-life-").removesuffix(
            "-windows-x86_64-portable.exe"
        )
        payload = home / "app" / version
        ready_marker = payload / "payload.ready"

        def ready_or_failed():
            if (data / "startup.failed").exists():
                raise AssertionError("The bundled launcher reported a startup error.")
            return json.loads((data / "console" / "ready.json").read_text(encoding="utf-8"))

        def stopped():
            return (
                not (data / "console" / "ready.json").exists()
                and not (data / "postgres16" / "postmaster.pid").exists()
            )

        def postgres_drive() -> str:
            lines = (data / "postgres16" / "postmaster.pid").read_bytes().splitlines()
            assert lines[1].isascii(), lines[1]
            active = Path(lines[1].decode("ascii"))
            assert active.samefile(data / "postgres16"), active
            drive = active.anchor.upper()
            assert drive not in existing_drives, drive
            return drive

        def double_click_entry(*, entry=program):
            # 不给启动参数，工作目录故意与 EXE 所在目录不同。
            started = time.monotonic()
            launcher_window = False
            with subprocess.Popen([str(entry)], cwd=profile, env=environment) as process:
                visible = visible_window_reader(process.pid)
                try:
                    while process.poll() is None:
                        if time.monotonic() >= started + 180:
                            raise AssertionError("Portable preparation did not finish in time")
                        launcher_window = launcher_window or visible()
                        time.sleep(0.05)
                    assert process.returncode == 0, process.returncode
                    return {
                        "launcher_ms": round((time.monotonic() - started) * 1000),
                        "launcher_window_visible": launcher_window,
                    }
                finally:
                    if process.poll() is None:
                        process.kill()

        def native_window(expected_page):
            def is_open():
                window = json.loads(
                    (data / "console" / "window-state.json").read_text(encoding="utf-8")
                )
                if (
                    window["visible"]
                    and not window["preparing"]
                    and window["path"].rstrip("/") in expected_page
                ):
                    return window
                return None

            return wait_for(is_open, "native console window did not show the expected page")

        def start(case, *, entry=program):
            clicked_ms = time.time_ns() // 1_000_000
            timing = double_click_entry(entry=entry)
            assert not timing["launcher_window_visible"], timing
            assert ready_marker.is_file(), payload
            boot = None
            for record in payload.glob("console-*/window-started.json"):
                early = json.loads(record.read_text(encoding="utf-8"))
                if early["at_ms"] >= clicked_ms:
                    boot = record.parent
                    break
            assert boot is not None, "The EXE did not open the main console during preparation"
            assert int((boot / "window.pid").read_text(encoding="ascii")) == early["pid"], early
            core_ready_ms = (boot / "core-files").stat().st_mtime_ns // 1_000_000
            payload_ready_ms = ready_marker.stat().st_mtime_ns // 1_000_000
            python = payload / "runtime" / "python" / "python.exe"
            check = subprocess.run(
                [str(python), "-c", "import ctypes, digital_life.local_console, psycopg"],
                env=environment,
                cwd=payload,
                capture_output=True,
                text=True,
                timeout=15,
            )
            assert check.returncode == 0, (check.returncode, check.stdout, check.stderr)

            live = wait_for(
                ready_or_failed,
                "portable EXE did not start",
            )

            def startup_window():
                opened = json.loads(
                    (data / "console" / "window-started.json").read_text(encoding="utf-8")
                )
                return opened if opened["at_ms"] >= clicked_ms else None

            startup = wait_for(startup_window, "portable window did not show its overview")
            window = native_window(app_pages)
            assert startup == early and startup["visible"] and startup["tray"], startup
            assert startup["path"] == "/console" and startup["preparing"], startup
            assert startup["pid"] == window["pid"] and startup["at_ms"] <= window["at_ms"]

            def rendered_scene():
                scene = json.loads(
                    (data / "console" / "scene-started.json").read_text(encoding="utf-8")
                )
                return scene if scene["pid"] == window["pid"] else None

            scene = wait_for(
                rendered_scene, "the console did not render its live scene", seconds=45
            )
            assert scene["at_ms"] >= startup["at_ms"], scene
            timings = {
                **timing,
                "payload_ready_ms": max(0, payload_ready_ms - clicked_ms),
                "main_console_visible_ms": startup["at_ms"] - clicked_ms,
                "core_files_ready_ms": core_ready_ms - clicked_ms,
                "main_console_connected_ms": window["at_ms"] - clicked_ms,
                "live_scene_visible_ms": scene["at_ms"] - clicked_ms,
            }
            startup_times[case] = timings
            print(f"Portable {case} launch timings: {json.dumps(timings)}", flush=True)
            return live

        def unlock(origin):
            api = build_opener(ProxyHandler({}), HTTPCookieProcessor(http.cookiejar.CookieJar()))
            proof = "T" * 43
            (data / "console" / ("login-" + hashlib.sha256(proof.encode()).hexdigest())).touch()

            def request(path, body=None, *, method=None, binary=False):
                encoded = None if body is None else json.dumps(body).encode()
                req = Request(
                    origin + path,
                    data=encoded,
                    method=method,
                    headers={"Origin": origin, "Content-Type": "application/json"},
                )
                with api.open(req, timeout=5) as response:
                    return response.read() if binary else json.load(response)

            request("/console/api/session/local", {"ticket": proof})
            state = request("/console/api/snapshot")
            assert state["display"] == "desktop"
            return request

        try:
            live = start("first")
            verify_early_navigation(payload, profile / "ui-only", environment)
            first_drive = postgres_drive()
            marker = next(home.glob("app/*/payload.ready"))
            extraction_time = marker.stat().st_mtime_ns
            window = native_window(app_pages)
            assert (data / ".env").is_file()
            assert not (local_app_data / "DigitalLife").exists()
            assert not double_click_entry()["launcher_window_visible"]
            assert ready_or_failed() == live
            assert native_window(app_pages)["pid"] == window["pid"]
            assert marker.stat().st_mtime_ns == extraction_time
            updates = data / "updates"
            (updates / "policy.json").write_text(
                '{"automatic_check":false,"automatic_update":false}', encoding="utf-8"
            )
            origin = live["origin"]
            request = unlock(origin)
            persona_path = "/v1/characters/test-roommate/persona"
            portrait_path = persona_path + "/portrait"
            initial = request(persona_path)
            portrait = request("/console/assets/makotsu-portrait.webp", binary=True)
            persona = request(
                persona_path,
                {
                    "if_revision": initial["revision"],
                    "fields": {**initial["fields"], "speech": "迁移验收用的说话口吻"},
                    "portrait": "data:image/webp;base64," + b64encode(portrait).decode("ascii"),
                },
                method="PUT",
            )
            assert persona["has_portrait"]
            portrait = request(portrait_path, binary=True)
            persisted = request(
                "/console/api/projects",
                {
                    "title": "Portable setup verification",
                    "version": 1,
                    "markdown": "# Test document",
                },
            )
            port_info = (data / "postgres16" / "postmaster.pid").read_bytes()
            python = next(home.glob("app/*/runtime/python/python.exe"))
            desktop = data / "desktop" / "runtime" / "desktop.json"
            wait_for(
                lambda: json.loads(desktop.read_text(encoding="utf-8")).get("state") == "connected",
                "desktop pet did not connect",
            )
            open_console(python, home, data, origin, "windows-portable-console", acceptance)
            before = request("/console/api/storage/status", {})
            assert Path(before["directory"]).resolve() == original.resolve(), before
            assert (
                Path(before["program_directory"]).resolve()
                == next(home.glob("app/*/payload.ready")).parent.resolve()
            ), before
            settings = request("/console/settings", binary=True).decode("utf-8")
            assert (
                "<h1>设置</h1>" in settings and 'href="/console/settings?tab=storage"' in settings
            )
            move = request("/console/api/storage/move", {"path": str(destination)})
            assert move["status"] == "pending"
            wait_for(stopped, "source database did not stop before migration")
            assert (original / "postgres16" / "PG_VERSION").is_file()
            data = destination
            live = wait_for(
                ready_or_failed, "application did not restart in the new storage folder"
            )
            moved_drive = postgres_drive()
            origin = live["origin"]
            native_window({"/console/settings"})
            request = unlock(origin)
            after = request("/console/api/storage/status", {})
            assert Path(after["directory"]).resolve() == destination.resolve(), after
            assert after["move"]["status"] == "done"
            assert Path(after["move"]["source"]).resolve() == original.resolve(), after
            assert (data / "postgres16" / "postmaster.pid").read_bytes() != port_info
            assert request(persona_path)["fields"] == persona["fields"]
            assert request(portrait_path, binary=True) == portrait
            assert request("/console/api/projects")["documents"] == [persisted]
            settings = request("/console/settings?tab=storage", binary=True).decode("utf-8")
            assert 'data-settings-tab="storage"' in settings and 'id="storage-move"' in settings
            assert (data / "updates" / "policy.json").read_bytes() == (
                original / "updates" / "policy.json"
            ).read_bytes()
            open_console(
                python,
                home,
                data,
                origin,
                "windows-portable-storage",
                acceptance,
                storage_page=True,
            )
            request("/console/api/application/exit", {})
            wait_for(stopped, "application did not stop after migration")
            wait_for(
                lambda: (
                    not {first_drive, moved_drive}.intersection(
                        drive.upper() for drive in os.listdrives()
                    )
                ),
                "temporary PostgreSQL drive was not released",
            )
            repair_file = marker.parent / "desktop" / "resources" / "app" / "digital-life.ico"
            expected_icon = repair_file.read_bytes()
            retained = marker.parent / "release.json"
            stamp = retained.stat()
            preserved_mtime = stamp.st_mtime_ns - 60 * 1_000_000_000
            os.utime(retained, ns=(stamp.st_atime_ns, preserved_mtime))
            repair_file.unlink()
            request = unlock(start("repair")["origin"])
            restart_drive = postgres_drive()
            native_window(app_pages)
            assert repair_file.read_bytes() == expected_icon
            assert retained.stat().st_mtime_ns == preserved_mtime
            assert marker.stat().st_mtime_ns != extraction_time
            assert request("/console/api/projects")["documents"] == [persisted]
            assert request(persona_path)["fields"] == persona["fields"]
            assert (
                Path(request("/console/api/storage/status", {})["directory"]).resolve()
                == destination.resolve()
            )
            request("/console/api/application/exit", {})
            wait_for(stopped, "second application did not stop")
            wait_for(
                lambda: restart_drive not in {drive.upper() for drive in os.listdrives()},
                "temporary PostgreSQL drive was not released after restart",
            )
            extraction_time = marker.stat().st_mtime_ns
            request = unlock(start("warm")["origin"])
            assert marker.stat().st_mtime_ns == extraction_time
            assert request(persona_path)["fields"] == persona["fields"]
            request("/console/api/application/exit", {})
            wait_for(stopped, "the final application did not stop")

            # 模拟把新版 EXE 放进旧版解包目录，而旧数据已迁移到另一处。
            installed_pet = data / "desktop" / "installed" / "desktop"
            installed_script = installed_pet / "desktop-pet.js"
            current_script = installed_script.read_bytes()
            # 旧候选包只记录了版本号。新版必须刷新同版本号的已安装桌宠。
            (installed_pet / "release-version").write_text(marker.parent.name, encoding="ascii")
            installed_script.write_bytes(b"// Earlier candidate")
            previous = marker.parent.parent / "0.0.1"
            saved_release = retained.read_bytes()
            wait_for(lambda: marker.parent.rename(previous), "could not move the stopped payload")
            (previous / "payload.ready").write_text(previous.name, encoding="ascii")
            previous_icon = previous / repair_file.relative_to(marker.parent)
            old_time = previous_icon.stat().st_mtime_ns - 3600 * 1_000_000_000
            os.utime(previous_icon, ns=(old_time, old_time))
            previous_core = previous / "portable_windows.py"
            os.utime(previous_core, ns=(old_time, old_time))
            # A same-length old file still needs to match the new payload's digest.
            previous_release = previous / retained.name
            changed_release = b"#" + saved_release[1:]
            previous_release.write_bytes(changed_release)
            entry = previous / program.name
            shutil.copyfile(program, entry)
            request = unlock(start("upgrade_from_unpacked_folder", entry=entry)["origin"])
            assert not (previous / "app").exists()
            assert repair_file.read_bytes() == expected_icon
            assert repair_file.stat().st_mtime_ns != previous_icon.stat().st_mtime_ns
            current_core = payload / previous_core.name
            assert current_core.stat().st_mtime_ns == previous_core.stat().st_mtime_ns
            assert retained.read_bytes() == saved_release
            assert previous_release.read_bytes() == changed_release
            wait_for(
                lambda: installed_script.read_bytes() == current_script,
                "application reused an outdated desktop plugin with the same version",
            )
            assert request("/console/api/projects")["documents"] == [persisted]
            request("/console/api/application/exit", {})
            wait_for(stopped, "the upgraded application did not stop")
            (acceptance / "result.json").write_text(
                json.dumps(
                    {
                        "portable_size_bytes": program.stat().st_size,
                        "clean_launch": True,
                        "unicode_path_without_short_name": True,
                        "as_invoker": True,
                        "branded_icon": True,
                        "repaired_missing_payload": True,
                        "preserved_matching_payload_files": True,
                        "skipped_extraction_when_complete": True,
                        "reused_payload_and_data_from_unpacked_folder": True,
                        "upgrade_console_skips_previous_payload": True,
                        "refreshed_desktop_plugin_with_same_version": True,
                        "exe_relative_directories": True,
                        "native_window": True,
                        "main_console_visible_before_service_connection": True,
                        "scene_preview_visible_without_local_service": True,
                        "live_scene_rendered_after_connection": True,
                        "main_console_navigable_before_local_service": True,
                        "main_console_window_kept_after_connection": True,
                        "no_preparation_popup": True,
                        "startup_times_ms": startup_times,
                        "single_instance": True,
                        "persisted_data": True,
                        "browser_login": True,
                        "migrated_data": True,
                    }
                )
                + "\n",
                encoding="utf-8",
            )
            print("Verified branded icon, asInvoker and missing-file recovery.", flush=True)
        except Exception:
            for directory in {original, destination}:
                if (directory / "console").is_dir():
                    (directory / "console" / "exit").touch()
                print_startup_logs(directory)
            migration_log = home / "storage-move.log"
            if migration_log.is_file():
                tail = migration_log.read_text(encoding="utf-8", errors="replace")[-7000:]
                print(tail.encode("ascii", "backslashreplace").decode("ascii"), flush=True)
            wait_for(stopped, "application could not stop", seconds=45)
            raise


if __name__ == "__main__":
    main()
