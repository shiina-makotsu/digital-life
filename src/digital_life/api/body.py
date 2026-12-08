"""角色躯体状态及明确的合成生理输入。"""

from fastapi import Depends, FastAPI
from pydantic import Field
from sqlalchemy import text

from digital_life.api.model_settings import Form
from digital_life.runtime.store import RuntimeTransaction
from digital_life.world.body import read_body
from digital_life.world.room import Room

BODY_STATE = "/v1/characters/{character_id}/body"


class BodyCondition(Form):
    temperature_c: float = Field(strict=True, ge=34, le=42)
    unwell: bool = Field(strict=True)
    pain: int | None = Field(default=None, strict=True, ge=0, le=100)


def mount_body_routes(app: FastAPI, repository, authenticate, clock) -> None:
    authorized = Depends(authenticate)

    @app.get(BODY_STATE, operation_id="getBodyState")
    def get_body(character_id: str, subject: str = authorized) -> dict:
        with repository.read() as connection:
            repository.get_grant(connection, character_id, subject, "character.read")
            state = repository.get_state(connection, character_id)
            return read_body(connection, character_id, state)

    @app.put(BODY_STATE, operation_id="setSimulatedBodyCondition")
    def set_body(character_id: str, body: BodyCondition, subject: str = authorized) -> dict:
        with repository.engine.begin() as connection:
            repository.get_grant(connection, character_id, subject, "character.admin")
            tx = RuntimeTransaction(connection, character_id, clock())
            connection.execute(
                text("""
                INSERT INTO body_conditions(character_id, temperature_tenths, unwell)
                VALUES (:character, :temperature, :unwell)
                ON CONFLICT (character_id) DO UPDATE SET
                    temperature_tenths=EXCLUDED.temperature_tenths, unwell=EXCLUDED.unwell
            """),
                {
                    "character": character_id,
                    "temperature": round(body.temperature_c * 10),
                    "unwell": body.unwell,
                },
            )
            if body.pain is not None:
                room = Room.load(tx)
                room.set_pain(body.pain)
                room.save()
            return read_body(connection, character_id, tx.state)
