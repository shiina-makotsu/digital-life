"""Exercise a release archive against an empty, disposable PostgreSQL database."""

import argparse
import hashlib
import json
import os
import platform
import signal
import socket
import subprocess
import sys
import tempfile
import time
from contextlib import contextmanager
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import ProxyHandler, Request, build_opener
from zipfile import ZipFile

PET = "builtin.desktop-pet"
WALLPAPER = "builtin.life-wallpaper"


def spare_port() -> int:
    with socket.socket() as server:
        server.bind(("127.0.0.1", 0))
        return server.getsockname()[1]


def stop(process: subprocess.Popen) -> None:
    if os.name == "nt":
        # The cmd launcher and its Python children belong to the disposable smoke run.
        subprocess.run(
            ["taskkill", "/PID", str(process.pid), "/T", "/F"],
            check=False,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
    elif process.poll() is None:
        os.killpg(process.pid, signal.SIGTERM)
    try:
        process.wait(timeout=8)
    except subprocess.TimeoutExpired:
        if os.name != "nt":
            os.killpg(process.pid, signal.SIGKILL)
        else:
            process.kill()
        process.wait(timeout=5)


@contextmanager
def start(command: list[str], stage: Path, environment: dict, name: str, *args: str):
    log_path = stage / f"{name}.log"
    with log_path.open("wb") as log:
        process = subprocess.Popen(
            [*command, *args],
            cwd=stage,
            env=environment,
            stdout=log,
            stderr=subprocess.STDOUT,
            start_new_session=os.name != "nt",
        )
        try:
            yield process
        finally:
            stop(process)


def wait_for_state(url: str, token: str, expected: str, process: subprocess.Popen) -> dict:
    deadline = time.monotonic() + 35
    request = Request(url, headers={"Authorization": f"Bearer {token}"})
    opener = build_opener(ProxyHandler({}))
    last_error: str | None = None
    while time.monotonic() < deadline:
        if process.poll() is not None:
            raise RuntimeError(
                f"Process exited with {process.returncode} while waiting for {expected}."
            )
        try:
            with opener.open(request, timeout=2) as reply:
                state = json.load(reply)
            if state["runtime_status"] == expected:
                return state
            last_error = f"runtime_status={state['runtime_status']}"
        except (URLError, TimeoutError) as error:
            last_error = str(error)
        time.sleep(0.25)
    raise RuntimeError(f"Expected runtime_status={expected}. Last observation: {last_error}")


def wait_for(description, process, condition, *, seconds=40) -> None:
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        if process.poll() is not None:
            break
        if condition():
            return
        time.sleep(0.2)
    raise RuntimeError(f"Did not observe {description}.")


def unpack(archive: Path, root: Path) -> None:
    if platform.system() == "Darwin":
        subprocess.run(["ditto", "-x", "-k", str(archive), str(root)], check=True)
    elif os.name == "nt":
        with ZipFile(archive) as zipped:
            zipped.extractall(root)
    else:
        subprocess.run(["unzip", "-q", str(archive), "-d", str(root)], check=True)


def smoke(archive: Path, database_url: str, *, gui: bool) -> None:
    expected = archive.with_suffix(".zip.sha256").read_text(encoding="ascii").split()[0]
    with archive.open("rb") as stream:
        if hashlib.file_digest(stream, "sha256").hexdigest() != expected:
            raise RuntimeError("Archive SHA-256 mismatch.")

    linux = platform.system() == "Linux"
    # Linux 的 SUID 宿主会拆分含空格的路径。其他平台继续测试带空格的解压目录。
    prefix = "digital-life-smoke-" if linux else "Digital Life smoke "
    with tempfile.TemporaryDirectory(prefix=prefix) as work:
        root = Path(work)
        unpack(archive, root)
        stage = root / archive.stem
        if platform.system() == "Darwin":
            subprocess.run(
                ["codesign", "--verify", "--deep", str(stage / "desktop/Makotsu.app")], check=True
            )
        if gui and linux and os.getenv("GITHUB_ACTIONS") == "true":
            # GitHub 的临时测试机没有为自带 Electron 程序放开用户命名空间。
            helper = stage / "desktop/chrome-sandbox"
            subprocess.run(["sudo", "chown", "root:root", str(helper)], check=True)
            subprocess.run(["sudo", "chmod", "4755", str(helper)], check=True)
        command = ["cmd.exe", "/d", "/c", "run.cmd"] if os.name == "nt" else ["sh", "./run.sh"]
        port = spare_port()
        environment = {
            **{key: value for key, value in os.environ.items() if not key.startswith("DL_")},
            "DIGITAL_LIFE_PYTHON": sys.executable,
            "DL_PORT": str(port),
            # GUI 构建机同时启动浏览器、Electron 和数据库，给验收角色留出调度余量。
            "DL_RUNTIME_LEASE_SECONDS": "45",
            "PYTHONUNBUFFERED": "1",
        }
        for args in (("install",), ("init", "--database-url", database_url)):
            subprocess.run([*command, *args], cwd=stage, env=environment, check=True)
        check = subprocess.run(
            [*command, "channel", "--config", "config/channel.example.toml", "--check"],
            cwd=stage,
            env=environment,
            capture_output=True,
            text=True,
        )
        if check.returncode != 1 or json.loads(check.stdout) != {"ready": False, "accounts": []}:
            raise RuntimeError("Packaged connector diagnostics did not match the disabled sample.")
        entries = dict(
            line.split("=", 1)
            for line in (stage / ".env").read_text(encoding="utf-8").splitlines()
            if line.startswith("DL_") and "=" in line
        )
        owner = entries["DL_FIXTURE_OWNER_TOKEN"]
        origin = f"http://127.0.0.1:{port}"
        url = origin + "/v1/characters/test-roommate"
        opener = build_opener(ProxyHandler({}))

        def api(path, *, token=owner, body=None, status=200, method=None):
            request = Request(
                url + path,
                data=json.dumps(body).encode() if body is not None else None,
                headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"},
                method=method or ("GET" if body is None else "PUT"),
            )
            try:
                with opener.open(request, timeout=3) as response:
                    assert response.status == status
                    return json.load(response)
            except HTTPError as error:
                if error.code != status:
                    raise
                return json.load(error)

        def console_smoke(combined):
            with opener.open(origin + "/console", timeout=3) as response:
                assert b"/console/scene/index.html" in response.read()
            with opener.open(
                origin + "/console/scene/assets/makotsu/makotsu_idle_front.png", timeout=4
            ) as response:
                assert response.read(8) == b"\x89PNG\r\n\x1a\n"
            for asset in (
                "bedroom/day",
                "bedroom/night",
                "makotsu/bedroom-poses",
                "makotsu/bedroom-desk",
            ):
                with opener.open(
                    f"{origin}/console/scene/assets/{asset}.webp", timeout=6
                ) as response:
                    assert response.headers["Content-Type"] == "image/webp"
                    header = response.read(12)
                    assert header[:4] == b"RIFF" and header[8:] == b"WEBP"
            login = Request(
                origin + "/console/api/session",
                data=json.dumps({"character_id": "test-roommate", "token": owner}).encode(),
                headers={"Content-Type": "application/json", "Origin": origin},
            )
            # 冷启动的 Intel Mac 同时调度 Electron、数据库与登录。保留真实登录断言并留出等待。
            with opener.open(login, timeout=10) as response:
                cookie = response.headers["Set-Cookie"].split(";", 1)[0]
            with opener.open(origin + "/console/persona", timeout=3) as response:
                assert b'id="persona-portrait"' in response.read()
            catalog = api("/persona")
            assert catalog["source"] == "builtin" and catalog["fields"]["name"] == "Makotsu"
            draft = api("/persona/recognize", body={"text": "性格：安静"}, method="POST")
            assert draft["fields"] == {"personality": "安静"}
            profile = api(
                "/persona",
                body={
                    "if_revision": catalog["revision"],
                    "fields": {**catalog["fields"], **draft["fields"]},
                },
            )
            assert profile["revision"] == 1 and profile["fields"]["personality"] == "安静"
            request = Request(url + "/persona/portrait?revision=1", headers={"Cookie": cookie})
            with opener.open(request, timeout=4) as response:
                assert response.headers["Content-Type"] == "image/webp"
                assert response.read(12)[8:] == b"WEBP"
            assert (
                api("/persona/actions?preset_id=builtin&revision=0")["actions"][0]["id"] == "idle"
            )
            request = Request(
                url + "/persona/actions/idle/media?preset_id=builtin&revision=0",
                headers={"Cookie": cookie},
            )
            with opener.open(request, timeout=25) as response:
                assert response.headers["Content-Type"] == "image/gif"
                assert response.read(6) in {b"GIF87a", b"GIF89a"}
            wait_for_state(url + "/state", owner, "running", combined)
            request = Request(origin + "/console/api/snapshot", headers={"Cookie": cookie})
            with opener.open(request, timeout=3) as response:
                snapshot = json.load(response)
            assert (
                snapshot["display"] == "desktop" and snapshot["life"]["runtime_status"] == "running"
            )
            request = Request(origin + "/console/api/server", headers={"Cookie": cookie})
            with opener.open(request, timeout=3) as response:
                assert json.load(response)["max_calls_per_round"] == 5

            def console_json(path, body=None):
                req = Request(
                    origin + "/console/api/" + path,
                    method="GET" if body is None else "PUT",
                    data=None if body is None else json.dumps(body).encode(),
                    headers={
                        "Cookie": cookie,
                        "Origin": origin,
                        "Content-Type": "application/json",
                    },
                )
                with opener.open(req, timeout=4) as response:
                    return json.load(response)

            scene_plugin = "builtin.life-scenes"
            state = next(
                plugin
                for plugin in console_json("plugins")["plugins"]
                if plugin["plugin_id"] == scene_plugin
            )
            assert not state["enabled"]
            console_json(
                "plugins/" + scene_plugin,
                {"if_revision": state["connection_revision"], "enabled": True},
            )
            if gui:
                wait_for(
                    "desktop pet stopped after enabling scenes",
                    combined,
                    lambda: lifecycle("desktop").get("state") == "stopped",
                )
            assert console_json("snapshot")["life"]["environment"] == "scenes"
            scene_path = origin + "/v1/characters/test-roommate/scenes/room"
            request = Request(
                scene_path,
                method="PUT",
                data=json.dumps(
                    {
                        "name": "发布包验收场景",
                        "image_base64": "iVBORw0KGgoAAAANSUhEUgAAAEAAAABACAIAAAAlC+aJAAAAY0lEQVR4nO3PQQ3AIADAQEAtepCDuongcVnSU9DOe/b4s6UDXjWgNaA1oDWgNaA1oDWgNaA1oDWgNaA1oDWgNaA1oDWgNaA1oDWgNaA1oDWgNaA1oDWgNaA1oDWgNaA1oDWgfW+sAjTaOuO/AAAAAElFTkSuQmCC",
                        "if_revision": 1,
                        "objects": ["bed", "computer"],
                    }
                ).encode(),
                headers={"Cookie": cookie, "Origin": origin, "Content-Type": "application/json"},
            )
            with opener.open(request, timeout=25) as response:
                room = json.load(response)["slots"]["room"]
            assert room["objects"] == ["bed", "computer"]
            photo = room["asset"]["digest"]
            request = Request(url + "/life/scene-assets/" + photo, headers={"Cookie": cookie})
            with opener.open(request, timeout=4) as response:
                assert response.headers["Content-Type"] == "image/webp"
                assert hashlib.sha256(response.read()).hexdigest() == photo
            setting(PET, True)
            projection = console_json("snapshot")["life"]
            assert projection["environment"] == "desktop" and projection["scene"] is None
            return cookie

        def console_command(cookie, kind):
            request = Request(
                origin + "/console/api/server/commands",
                data=json.dumps({"type": kind, "args": {}}).encode(),
                headers={
                    "Cookie": cookie,
                    "Content-Type": "application/json",
                    "Origin": origin,
                    "Idempotency-Key": "package-console-" + kind,
                },
            )
            with opener.open(request, timeout=3) as response:
                assert response.status == 202
                status_url = json.load(response)["status_url"]
            return status_url.removeprefix(url.removeprefix(origin))

        log = stage / "combined.log"
        install_dir = stage / "desktop/installed"
        pet_files = install_dir / "desktop"
        wallpaper_files = install_dir / "wallpaper"
        process_status = stage / "desktop/runtime"

        def logged(message):
            return message in log.read_text(encoding="utf-8", errors="replace")

        def lifecycle(surface):
            try:
                return json.loads((process_status / f"{surface}.json").read_text(encoding="utf-8"))
            except (FileNotFoundError, json.JSONDecodeError):
                return {}

        def setting(plugin, enabled, installed=None):
            listing = api("/presentation-plugins")
            if plugin:
                path = f"/presentation-plugins/{plugin}"
                view = next(
                    row for row in listing["plugins"] if row["manifest"]["plugin_id"] == plugin
                )
            else:
                path, view = "/desktop-plugin", listing["desktop"]
            payload = {"enabled": enabled, "if_revision": view["connection_revision"]}
            if installed is not None:
                payload["installed"] = installed
            return api(path, body=payload)

        try:
            args = () if gui else ("start", "--headless")
            with start(command, stage, environment, "combined", *args) as combined:
                initial = wait_for_state(url + "/state", owner, "running", combined)
                if gui:
                    wait_for(
                        "initial desktop pet projection",
                        combined,
                        lambda: lifecycle("desktop").get("state") == "connected",
                    )
                console_cookie = console_smoke(combined)
                update = api("/application-updates")
                assert update["installed_version"] == archive.stem.split("-")[2]
                assert update["automatic_check"] and update["automatic_update"]
                saved = api(
                    "/application-updates",
                    body={"automatic_check": False, "automatic_update": True},
                )
                assert not saved["automatic_check"] and saved["automatic_update"]
                listing = api("/presentation-plugins")
                assert listing["desktop"]["enabled"]
                assert [row["enabled"] for row in listing["plugins"]] == [True, False]
                wait_for(
                    "both bundled payloads",
                    combined,
                    lambda: (
                        (pet_files / "desktop-pet.js").is_file()
                        and (wallpaper_files / "wallpaper-plugin.js").is_file()
                    ),
                )
                if os.name == "nt":
                    assert (wallpaper_files / "WallpaperBridge.exe").is_file()
                    assert (pet_files / "DesktopFilesBridge.exe").is_file()
                assert (pet_files / "desktop-file-interactions.js").is_file()
                if gui:
                    wait_for(
                        "desktop pet projection",
                        combined,
                        lambda: lifecycle("desktop").get("state") == "connected",
                    )
                first_pet_launch = lifecycle("desktop").get("launch_id")
                if gui:
                    assert first_pet_launch
                assert not (process_status / "wallpaper.json").exists()
                pet_token = entries["DL_DESKTOP_PET_TOKEN"]
                wall_token = entries["DL_LIFE_WALLPAPER_TOKEN"]
                api("/life", token=pet_token)
                api("/life", token=wall_token, status=403)
                api("/state", token=pet_token, status=403)

                setting(WALLPAPER, True)
                if gui:
                    wait_for(
                        "explicitly enabled wallpaper projection",
                        combined,
                        lambda: lifecycle("wallpaper").get("state") == "connected",
                    )
                setting(PET, False, installed=False)
                wait_for("pet payload removal", combined, lambda: not pet_files.exists())
                if gui:
                    assert lifecycle("desktop").get("state") == "stopped"
                api("/life", token=pet_token, status=403)
                api("/life", token=wall_token)
                assert not logged("Desktop plugin stopped: wallpaper")

                setting(None, False)
                api("/life", token=wall_token, status=403)
                if gui:
                    wait_for(
                        "wallpaper stopped by the desktop switch",
                        combined,
                        lambda: lifecycle("wallpaper").get("state") == "stopped",
                    )
                assert not api("/desktop-plugin")["enabled"]

                setting(WALLPAPER, False, installed=False)
                wait_for(
                    "wallpaper payload removal", combined, lambda: not wallpaper_files.exists()
                )
                setting(PET, False, installed=True)
                wait_for(
                    "pet payload reinstallation",
                    combined,
                    lambda: (pet_files / "desktop-pet.js").is_file(),
                )
                api("/life", token=pet_token, status=403)
                setting(None, True)
                setting(PET, True)
                if gui:
                    wait_for(
                        "pet projection after reinstallation",
                        combined,
                        lambda: (
                            lifecycle("desktop").get("state") == "connected"
                            and lifecycle("desktop").get("launch_id")
                            not in {None, first_pet_launch}
                        ),
                    )
                assert api("/life", token=pet_token)["sleep_phase"] == initial["sleep"]["phase"]
                wait_for_state(url + "/state", owner, "running", combined)
                console_command(console_cookie, "prepare_shutdown")
                offline = wait_for_state(url + "/state", owner, "offline", combined)
                assert offline["sleep"]["phase"] == "forced_sleep"
                wake_operation = console_command(console_cookie, "wake")

                def wake_succeeded():
                    operation = api(wake_operation)
                    if operation["status"] == "failed":
                        raise RuntimeError(f"The wake command failed: {operation}")
                    return operation["status"] == "succeeded"

                # 上个运行器释放角色后可能仍在退出。控制面会等启动租约到期再试一次。
                wake_timeout = int(environment["DL_RUNTIME_LEASE_SECONDS"]) + 15
                wait_for("wake command completed", combined, wake_succeeded, seconds=wake_timeout)
                wait_for(
                    "role awake after console wake",
                    combined,
                    lambda: api("/state")["sleep"]["phase"] == "awake",
                )
                wait_for_state(url + "/state", owner, "running", combined)
                setting(None, False)
                if gui:
                    wait_for(
                        "pet shutdown after the final switch",
                        combined,
                        lambda: (
                            log.read_text(encoding="utf-8", errors="replace").count(
                                "Desktop plugin stopped: desktop"
                            )
                            >= 2
                        ),
                    )
        except Exception:
            if log.is_file():
                print(log.read_text(encoding="utf-8", errors="replace")[-7000:], file=sys.stderr)
            for surface in ("desktop", "wallpaper"):
                print(f"{surface} lifecycle: {lifecycle(surface)}", file=sys.stderr)
            raise
    print(f"{archive.name}: core and desktop plugin lifecycle verified (GUI={gui})")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dist", default=Path("dist/releases"), type=Path)
    parser.add_argument(
        "--gui", action="store_true", help="also launch the packaged desktop displays"
    )
    args = parser.parse_args()
    url = os.getenv("DL_RELEASE_TEST_DATABASE_URL")
    if not url:
        raise SystemExit(
            "Set DL_RELEASE_TEST_DATABASE_URL to an empty, disposable PostgreSQL database."
        )
    archives = list(args.dist.glob("digital-life-*.zip"))
    if len(archives) != 1:
        raise SystemExit(f"Expected exactly one native release archive in {args.dist}.")
    smoke(archives[0].resolve(), url, gui=args.gui)


if __name__ == "__main__":
    main()
