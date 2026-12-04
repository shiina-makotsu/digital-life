from sqlalchemy import text

DEFAULT_MAX_CALLS = 5


def model_limits(connection, character_id: str) -> dict:
    row = (
        connection.execute(
            text("""
            SELECT max_calls_per_round, revision FROM console_runtime_limits
            WHERE character_id=:character
        """),
            {"character": character_id},
        )
        .mappings()
        .one_or_none()
    )
    return dict(row) if row else {"max_calls_per_round": DEFAULT_MAX_CALLS, "revision": 1}
