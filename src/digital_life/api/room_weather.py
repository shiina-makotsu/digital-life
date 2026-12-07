"""Authenticated weather settings and forecast."""

from fastapi import Depends, FastAPI, Response
from pydantic import Field

from digital_life.api.model_settings import Form
from digital_life.errors import ApplicationError
from digital_life.plugins.weather import find_addresses, forecast_view, save_location

PATH = "/console/api/weather"


class Location(Form):
    latitude: float = Field(ge=-90, le=90, allow_inf_nan=False)
    longitude: float = Field(ge=-180, le=180, allow_inf_nan=False)
    label: str = Field(max_length=400)


class Search(Form):
    address: str = Field(min_length=2, max_length=350)


def mount_room_weather(app: FastAPI, repository, clock, require_session) -> None:
    browser = Depends(require_session)

    def owner(connection, session):
        character = session["character_id"]
        repository.get_grant(connection, character, session["subject_id"], "character.admin")
        return character

    @app.get(PATH, include_in_schema=False)
    def weather(response: Response, session: dict = browser) -> dict:
        response.headers["Cache-Control"] = "no-store"
        with repository.read() as connection:
            character = owner(connection, session)
        return forecast_view(repository, character, clock())

    @app.post(PATH + "/search", include_in_schema=False)
    def search(form: Search, session: dict = browser) -> dict:
        with repository.read() as connection:
            owner(connection, session)
        query = form.address.strip()
        if len(query) < 2:
            raise ApplicationError(422, "invalid_request")
        return {"locations": find_addresses(query)}

    @app.put(PATH + "/address", include_in_schema=False)
    def update_address(form: Location, session: dict = browser) -> dict:
        if not form.label.strip():
            raise ApplicationError(422, "invalid_request")
        with repository.engine.begin() as connection:
            save_location(connection, owner(connection, session), "address", form.model_dump())
        return {"saved": True}

    @app.delete(PATH + "/address", include_in_schema=False)
    def use_device(session: dict = browser) -> dict:
        with repository.engine.begin() as connection:
            save_location(connection, owner(connection, session), "device", None)
        return {"saved": True}

    @app.put(PATH + "/device", include_in_schema=False)
    def update_device(form: Location, session: dict = browser) -> dict:
        location = {
            "latitude": round(form.latitude, 2),
            "longitude": round(form.longitude, 2),
            "label": "设备定位",
        }
        with repository.engine.begin() as connection:
            save_location(connection, owner(connection, session), "device", location)
        return {"saved": True}
