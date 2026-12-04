from datetime import timedelta

from cryptography.fernet import Fernet

from digital_life.api.app import create_app
from digital_life.config import SYNTHETIC_ANCHOR, Settings
from digital_life.contracts import BASELINE, OPENAPI, PROFILE, accepts_schema
from digital_life.cursors import CursorCodec, CursorScope


def test_registered_operations_match_w1_contract():
    app = create_app(Settings("postgresql+psycopg:///unused", Fernet.generate_key(), ()))
    implemented = {route.operation_id for route in app.routes}
    assert implemented == set(PROFILE["operation_ids"]) == set(BASELINE["w1"]["operations"])
    assert OPENAPI["info"]["version"] == BASELINE["public_api"]["version"]


def test_cursor_rejects_other_subjects_revisions_and_expiration():
    codec = CursorCodec(Fernet.generate_key())
    scope = CursorScope("reader", "role", 4)
    token = codec.encode(scope, 8, SYNTHETIC_ANCHOR)
    assert codec.decode(token, scope, SYNTHETIC_ANCHOR) == 8
    assert codec.decode(token, CursorScope("other", "role", 4), SYNTHETIC_ANCHOR) is None
    assert codec.decode(token, CursorScope("reader", "role", 5), SYNTHETIC_ANCHOR) is None
    assert codec.decode(token, scope, SYNTHETIC_ANCHOR + timedelta(days=2)) is None
    assert codec.decode(token + "?", scope, SYNTHETIC_ANCHOR) is None
    life = CursorScope("reader", "role", 4, "life:desktop:1")
    life_token = codec.encode(life, 8, SYNTHETIC_ANCHOR)
    assert codec.decode(life_token, life, SYNTHETIC_ANCHOR) == 8
    assert codec.decode(life_token, scope, SYNTHETIC_ANCHOR) is None
    assert codec.decode(token, life, SYNTHETIC_ANCHOR) is None


def test_presentation_operations_match_the_life_profile_contract():
    app = create_app(
        Settings("postgresql+psycopg:///unused", Fernet.generate_key(), (), life_enabled=True)
    )
    implemented = {route.operation_id for route in app.routes if route.include_in_schema} - set(
        PROFILE["operation_ids"]
    )
    assert implemented == set(OPENAPI["x-presentation-profile"]["operation_ids"])
    public_count = sum(
        len(set(item) & {"get", "post", "put", "delete"}) for item in OPENAPI["paths"].values()
    )
    assert public_count == BASELINE["public_api"]["operations"]


def test_empty_event_page_has_an_opaque_next_cursor():
    assert accepts_schema("EventPage", {"events": [], "next_cursor": "new", "has_more": False})
    assert not accepts_schema("EventPage", {"events": [], "next_cursor": "new", "has_more": True})


def test_connection_settings_operations_are_listed_in_the_public_contract():
    app = create_app(
        Settings(
            "postgresql+psycopg:///unused", Fernet.generate_key(), (), integrations_enabled=True
        )
    )
    names = {
        operation["operationId"]
        for path in app.openapi()["paths"].values()
        for operation in path.values()
        if isinstance(operation, dict) and "operationId" in operation
    }
    present = set(OPENAPI["x-settings-profile"]["operation_ids"])
    assert present <= names
    assert OPENAPI["x-settings-profile"]["default_chat_access"] == "closed"
    social = OPENAPI["x-social-agenda-profile"]
    assert set(social["operation_ids"]) <= names
    assert social["policy_version"] == BASELINE["social_agenda"]["policy_version"]
    profile = OPENAPI["x-memory-learning-profile"]
    assert set(profile["operation_ids"]) <= names
    assert (profile["decision_id"], profile["revision"]) == (
        BASELINE["memory_learning"]["decision_id"],
        BASELINE["memory_learning"]["revision"],
    )
