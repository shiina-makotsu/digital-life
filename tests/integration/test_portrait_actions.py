import base64
from dataclasses import replace
from io import BytesIO

from conftest import fixture_header, start_http
from PIL import Image

from digital_life.config import FIXTURE_CHARACTER
from digital_life.contracts import accepts_schema

URI = f"/v1/characters/{FIXTURE_CHARACTER}/persona/actions"
OWNER = fixture_header(0)
BUILTIN = {"preset_id": "builtin", "revision": 0}


def data_url(frame, format):
    data = BytesIO()
    frame.save(data, format)
    return f"data:image/{format.lower()};base64," + base64.b64encode(data.getvalue()).decode()


def test_portrait_action_edit_frame_order_timing_media_and_restore(database):
    _, _, _, baseline = database
    with start_http(replace(baseline, life_enabled=True)) as client:
        assert client.get(URI, params=BUILTIN, headers=fixture_header(1)).status_code == 403
        index = client.get(URI, params=BUILTIN, headers=OWNER).json()
        assert accepts_schema("PortraitActionList", index)
        assert {"idle", "walk", "chair_rest", "prone_rest"} <= {a["id"] for a in index["actions"]}
        action = URI + "/idle"
        old = client.get(action + "/media", params={**BUILTIN, "frame": 1}, headers=OWNER)
        assert old.content.startswith(b"\x89PNG")
        changed = client.put(
            action,
            headers=OWNER,
            params=BUILTIN,
            json={
                "if_revision": 0,
                "name": "正面缓动",
                "total_ms": 740,
                "frames": [
                    {"source": 1, "duration_ms": 120},
                    {"source": 0, "duration_ms": 200},
                    {
                        "data": data_url(Image.new("RGBA", (42, 42), "purple"), "PNG"),
                        "duration_ms": 120,
                    },
                ],
            },
        ).json()
        assert accepts_schema("PortraitActionView", changed) and sum(changed["durations"]) == 740
        assert (
            client.get(action + "/media", params={**BUILTIN, "frame": 0}, headers=OWNER).content
            == old.content
        )
        assert (
            client.get(
                action + "/media", params={**BUILTIN, "action_revision": 0}, headers=OWNER
            ).status_code
            == 409
        )
        gif = client.get(action + "/media", params=BUILTIN, headers=OWNER)
        assert gif.headers["content-type"] == "image/gif"
        with Image.open(BytesIO(gif.content)) as loop:
            assert loop.info["loop"] == 0 and loop.n_frames == 3
            assert sum(loop.seek(i) or loop.info["duration"] for i in range(loop.n_frames)) == 740
        hidden = client.post(
            action + "/visibility",
            params=BUILTIN,
            headers=OWNER,
            json={"if_revision": changed["revision"], "hidden": True},
        ).json()
        assert hidden["hidden"]
        assert client.get(action, params=BUILTIN, headers=OWNER).status_code == 404
        restored = client.post(
            action + "/visibility",
            params=BUILTIN,
            headers=OWNER,
            json={"if_revision": hidden["revision"], "hidden": False},
        ).json()
        assert restored["name"] == "正面缓动" and not restored["hidden"]


def test_gif_import_stays_with_the_selected_portrait(database):
    _, _, _, baseline = database
    with start_http(replace(baseline, life_enabled=True)) as client:
        persona = URI.removesuffix("/actions")
        picture = Image.new("RGB", (45, 60), "beige")
        profile = client.put(
            persona,
            headers=OWNER,
            json={
                "if_revision": 0,
                "fields": {"name": "新角色"},
                "portrait": data_url(picture, "PNG"),
            },
        ).json()
        selected = {"preset_id": profile["preset_id"], "revision": profile["preset_revision"]}
        uploaded = BytesIO()
        picture.save(
            uploaded,
            "GIF",
            save_all=True,
            append_images=[Image.new("RGB", picture.size, "purple")],
            duration=[220, 320],
            loop=0,
        )
        content = "data:image/gif;base64," + base64.b64encode(uploaded.getvalue()).decode()
        assert client.get(URI, params=selected, headers=OWNER).json()["actions"] == []
        action = client.put(
            URI + "/breathe",
            params=selected,
            headers=OWNER,
            json={"if_revision": 0, "name": "呼吸", "animation": content},
        ).json()
        assert action["durations"] == [220, 320]
        assert client.get(URI + "/breathe", params=BUILTIN, headers=OWNER).status_code == 404
