"""Weather for the selected device location or address."""

import json
from datetime import timedelta
from threading import Lock
from time import monotonic
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from sqlalchemy import text

from digital_life.adapters.storage.repository import utc_text
from digital_life.errors import ApplicationError

GEOCODER = "https://nominatim.openstreetmap.org/search"
FORECAST = "https://api.open-meteo.com/v1/forecast"
REFRESH_INTERVAL = timedelta(minutes=15)
SUMMER_SLEEP_C = 24
search_lock = Lock()
search_at = float("-inf")
search_cache: dict[str, list[dict]] = {}


def provider_json(base: str, params: dict):
    query = Request(
        base + "?" + urlencode(params),
        headers={
            "User-Agent": "Digital-Life/1.0 (https://github.com/shiina-makotsu/digital-life)",
            "Accept": "application/json",
        },
    )
    with urlopen(query, timeout=5) as response:
        return json.loads(response.read(512 * 1024))


def find_addresses(query: str) -> list[dict]:
    global search_at
    key = query.casefold()
    with search_lock:
        if key in search_cache:
            return search_cache[key]
        if monotonic() - search_at < 1:
            raise ApplicationError(429, "weather_search_limited")
        search_at = monotonic()
    try:
        raw = provider_json(
            GEOCODER, {"q": query, "format": "jsonv2", "limit": 6, "accept-language": "zh-CN,zh,en"}
        )
        results = [
            {
                "latitude": float(place["lat"]),
                "longitude": float(place["lon"]),
                "label": str(place["display_name"])[:400],
            }
            for place in raw
        ]
    except (OSError, KeyError, TypeError, ValueError):
        raise ApplicationError(503, "weather_address_unavailable") from None
    with search_lock:
        if len(search_cache) >= 128:
            search_cache.pop(next(iter(search_cache)))
        search_cache[key] = results
    return results


def read_location(connection, character: str) -> dict:
    row = (
        connection.execute(
            text("""
        SELECT mode, location, forecast, updated_at, next_refresh_at
        FROM room_weather WHERE character_id=:character
    """),
            {"character": character},
        )
        .mappings()
        .one_or_none()
    )
    return (
        dict(row)
        if row
        else {
            "mode": "device",
            "location": None,
            "forecast": None,
            "updated_at": None,
            "next_refresh_at": None,
        }
    )


def save_location(connection, character: str, mode: str, location: dict | None) -> None:
    connection.execute(
        text("""
        INSERT INTO room_weather(character_id, mode, location)
        VALUES (:character, :mode, CAST(:location AS jsonb))
        ON CONFLICT (character_id) DO UPDATE SET mode=EXCLUDED.mode, location=EXCLUDED.location,
            forecast=NULL, updated_at=NULL, next_refresh_at=NULL
        WHERE (:mode != 'device' OR :device_update = false OR room_weather.mode = 'device')
          AND (room_weather.mode, room_weather.location) IS DISTINCT FROM
              (EXCLUDED.mode, EXCLUDED.location)
    """),
        {
            "character": character,
            "mode": mode,
            "location": json.dumps(location) if location else None,
            "device_update": mode == "device" and location is not None,
        },
    )


def fetch_forecast(location: dict) -> dict:
    current_fields = (
        "temperature_2m",
        "apparent_temperature",
        "relative_humidity_2m",
        "weather_code",
        "wind_speed_10m",
        "is_day",
    )
    daily_fields = (
        "weather_code",
        "temperature_2m_min",
        "temperature_2m_max",
        "precipitation_probability_max",
    )
    raw = provider_json(
        FORECAST,
        {
            "latitude": location["latitude"],
            "longitude": location["longitude"],
            "current": ",".join(current_fields),
            "daily": ",".join(daily_fields),
            "timezone": "auto",
            "forecast_days": 5,
        },
    )
    current = raw["current"]
    daily = raw["daily"]
    return {
        "current": {key: current[key] for key in (*current_fields, "time")},
        "days": [
            {"date": date, **{key: daily[key][i] for key in daily_fields}}
            for i, date in enumerate(daily["time"])
        ],
        "timezone": raw["timezone"],
    }


def forecast_view(repository, character: str, now) -> dict:
    with repository.engine.begin() as connection:
        saved = read_location(connection, character)
        location = saved["location"]
        should_refresh = location is not None and (
            saved["next_refresh_at"] is None or saved["next_refresh_at"] <= now
        )
        claimed = (
            should_refresh
            and connection.execute(
                text("""
            UPDATE room_weather SET next_refresh_at=:retry
            WHERE character_id=:character AND location=CAST(:location AS jsonb)
                AND (next_refresh_at IS NULL OR next_refresh_at<=:now)
            RETURNING next_refresh_at
        """),
                {
                    "character": character,
                    "location": json.dumps(location),
                    "now": now,
                    "retry": now + timedelta(minutes=2),
                },
            ).scalar_one_or_none()
        )
    if claimed:
        try:
            forecast = fetch_forecast(location)
        except (OSError, ValueError, KeyError, IndexError, TypeError):
            forecast = None
        if forecast is not None:
            with repository.engine.begin() as connection:
                connection.execute(
                    text("""
                    UPDATE room_weather SET forecast=CAST(:forecast AS jsonb), updated_at=:now,
                        next_refresh_at=:next
                    WHERE character_id=:character AND location=CAST(:location AS jsonb)
                        AND next_refresh_at=:claimed
                """),
                    {
                        "character": character,
                        "location": json.dumps(location),
                        "forecast": json.dumps(forecast),
                        "now": now,
                        "next": now + REFRESH_INTERVAL,
                        "claimed": claimed,
                    },
                )
        with repository.read() as connection:
            saved = read_location(connection, character)
    updated = saved["updated_at"]
    return {
        "mode": saved["mode"],
        "location": saved["location"],
        "forecast": saved["forecast"],
        "updated_at": utc_text(updated) if updated else None,
        "stale": updated is not None and now - updated > REFRESH_INTERVAL * 2,
    }


def refresh_configured_locations(repository, now) -> None:
    with repository.read() as connection:
        ready = (
            connection.execute(
                text("""
            SELECT character_id FROM room_weather WHERE location IS NOT NULL
                AND (next_refresh_at IS NULL OR next_refresh_at<=:now)
            ORDER BY next_refresh_at NULLS FIRST LIMIT 4
        """),
                {"now": now},
            )
            .scalars()
            .all()
        )
    for character in ready:
        forecast_view(repository, character, now)


def cached_temperature(connection, character: str, now) -> float | None:
    saved = read_location(connection, character)
    if saved["updated_at"] is not None and now - saved["updated_at"] <= timedelta(hours=2):
        return saved["forecast"]["current"]["temperature_2m"]
    return None


def outfit_for_temperature(temperature: float | None) -> str:
    return "underwear" if temperature is not None and temperature >= SUMMER_SLEEP_C else "pajamas"


def sleep_outfit(connection, character: str, now) -> str:
    return outfit_for_temperature(cached_temperature(connection, character, now))
