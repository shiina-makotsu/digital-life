from dataclasses import replace
from datetime import timedelta

from conftest import START, TOKENS, fixture_header, start_http
from sqlalchemy import text

from digital_life.config import FIXTURE_CHARACTER
from digital_life.plugins import weather
from digital_life.runtime.store import RuntimeTransaction
from digital_life.world.policy import DRAFT_NOTES
from digital_life.world.reading import bookshelf_entry
from digital_life.world.room import Room


def authenticate(client):
    origin = {"Origin": str(client.base_url).rstrip("/")}
    client.post(
        "/console/api/session",
        headers=origin,
        json={
            "character_id": FIXTURE_CHARACTER,
            "token": TOKENS[0][1].decode(),
        },
    ).raise_for_status()
    return origin


def test_details_show_actual_draft_reading_and_device_contents(database):
    _, engine, _, settings = database
    records = {}
    with engine.begin() as connection:
        connection.execute(text("UPDATE characters SET sleep_phase='awake', sleep_since=NULL"))
        for i, kind in enumerate(("draft", "read", "use_computer")):
            now = START + timedelta(seconds=i + 1)
            room = Room.load(RuntimeTransaction(connection, FIXTURE_CHARACTER, now))
            assert room.start(kind, f"detail:{kind}")
            entry = room.activities("primary")[0]
            records[kind] = entry["activity_id"]
            room.finish(entry, now.date().isoformat())
            room.save()

    path = "/console/api/activities"
    with start_http(replace(settings, life_enabled=True)) as client:
        assert client.get(path, headers=fixture_header(1)).status_code == 401
        authenticate(client)
        entries = client.get(path).json()["activities"]
        assert [entry["kind"] for entry in entries] == ["use_computer", "read", "draft"]
        assert (
            client.get(path, params={"before": entries[0]["activity_id"]}).json()["activities"]
            == entries[1:]
        )
        details = {
            kind: client.get(f"{path}/{activity}").json() for kind, activity in records.items()
        }
        assert details["draft"]["content"]["sections"] == [DRAFT_NOTES[0]]
        assert details["read"]["content"] == bookshelf_entry(1)
        assert details["use_computer"]["content"]["sections"] == [DRAFT_NOTES[0]]
        assert [op["phase"] for op in details["use_computer"]["operations"]] == [
            "opened",
            "completed",
        ]


def test_address_weather_drives_forecast_and_sleepwear(database, monkeypatch):
    _, _, _, settings = database
    location = {"latitude": -33.86, "longitude": 151.21, "label": "悉尼歌剧院，澳大利亚"}
    address = "Bennelong Point, Sydney NSW 2000, Australia"
    calls = []

    def provider(base, params):
        calls.append(base)
        if base == weather.GEOCODER:
            assert params["q"] == address
            return [{"lat": "-33.86", "lon": "151.21", "display_name": location["label"]}]
        assert params["latitude"] == -33.86 and params["timezone"] == "auto"
        return {
            "timezone": "Australia/Sydney",
            "current": {
                "time": "2026-12-03T14:30",
                "temperature_2m": 28,
                "apparent_temperature": 30,
                "relative_humidity_2m": 70,
                "weather_code": 0,
                "wind_speed_10m": 7,
                "is_day": 1,
            },
            "daily": {
                "time": ["2026-12-03"],
                "temperature_2m_min": [20],
                "temperature_2m_max": [29],
                "weather_code": [1],
                "precipitation_probability_max": [5],
            },
        }

    monkeypatch.setattr(weather, "provider_json", provider)
    path = "/console/api/weather"
    with start_http(replace(settings, life_enabled=True)) as client:
        assert client.get(path).status_code == 401
        origin = authenticate(client)
        initial = client.get(path).json()
        assert initial["mode"] == "device" and initial["location"] is None
        match = client.post(path + "/search", headers=origin, json={"address": address}).json()[
            "locations"
        ][0]
        assert match == location
        client.put(path + "/address", headers=origin, json=match).raise_for_status()
        forecast = client.get(path).json()["forecast"]
        assert forecast["current"]["temperature_2m"] == 28
        assert forecast["days"][0]["temperature_2m_min"] == 20
        assert client.get(path).json()["forecast"] == forecast
        assert calls == [weather.GEOCODER, weather.FORECAST]
        assert (
            client.get("/console/api/snapshot").json()["life"]["scene"]["bedroom"]["sleep_outfit"]
            == "underwear"
        )
        client.put(
            path + "/device", headers=origin, json={**match, "latitude": 41}
        ).raise_for_status()
        assert client.get(path).json()["location"] == location
        client.delete(path + "/address", headers=origin).raise_for_status()
        assert client.get(path).json()["location"] is None
        assert (
            client.get("/console/api/snapshot").json()["life"]["scene"]["bedroom"]["sleep_outfit"]
            == "pajamas"
        )
