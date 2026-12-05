"""Public outbox endpoints. Actual dispatch is performed outside the server."""

from collections.abc import Callable
from datetime import datetime
from typing import Literal

from fastapi import Body, Depends, FastAPI, Header, Query
from sqlalchemy.engine import Engine

from digital_life.adapters.models.live_chat import ConfiguredChat
from digital_life.adapters.storage.outbox import Outbox
from digital_life.contracts import accepts_schema
from digital_life.cursors import CursorCodec
from digital_life.errors import ApplicationError

DELIVERIES = "/v1/characters/{character_id}/deliveries"


def body_for(schema: str, body: object) -> dict:
    if not accepts_schema(schema, body):
        raise ApplicationError(400, "invalid_request")
    for key in ("channel_id", "lease_id", "receipt_id", "evidence_ref"):
        if key in body and len(body[key].encode()) > 512:
            raise ApplicationError(400, "invalid_request")
    return body


def mount_delivery_routes(
    app: FastAPI,
    engine: Engine,
    authenticated_subject: Callable,
    clock: Callable[[], datetime],
    cursor_codec: CursorCodec,
    chat_model: ConfiguredChat | None = None,
) -> Outbox:
    outbox = Outbox(engine, cursor_codec)
    authenticated = Depends(authenticated_subject)

    @app.post(DELIVERIES + "/claim", operation_id="claimDeliveries")
    def claim_deliveries(
        character_id: str, body: object = Body(), subject: str = authenticated
    ) -> dict:
        request = body_for("ClaimRequest", body)
        result = outbox.claim(
            character_id,
            subject,
            request["channel_id"],
            1 if chat_model else request["limit"],
            clock(),
        )
        if chat_model:
            for item in result["deliveries"]:
                chat_model.render(
                    character_id, subject, item, clock, claim_id=request.get("claim_id")
                )
        return result

    @app.post(DELIVERIES + "/reply-activity", operation_id="getReplyActivity")
    def get_reply_activity(
        character_id: str, body: object = Body(), subject: str = authenticated
    ) -> dict:
        request = body_for("ReplyActivityRequest", body)
        if chat_model is None:
            with engine.connect() as connection:
                grant = outbox.repository.get_grant(
                    connection, character_id, subject, "channel.outbound"
                )
                if request["channel_id"] != grant["channel_id"]:
                    raise ApplicationError(404, "not_found")
            return {"rounds": []}
        return chat_model.reply_activity(
            character_id, subject, request["channel_id"], request["claim_id"], clock()
        )

    @app.post(DELIVERIES + "/{delivery_id}/begin", operation_id="beginDelivery")
    def begin_delivery(
        character_id: str, delivery_id: str, body: object = Body(), subject: str = authenticated
    ) -> dict:
        request = body_for("BeginDelivery", body)
        return outbox.begin(character_id, subject, delivery_id, request["lease_id"], clock())

    @app.post(DELIVERIES + "/{delivery_id}/revoke", operation_id="revokeDelivery")
    def revoke_delivery(character_id: str, delivery_id: str, subject: str = authenticated) -> dict:
        return outbox.revoke(character_id, subject, delivery_id, clock())

    @app.post(DELIVERIES + "/{delivery_id}/receipts", operation_id="recordDeliveryReceipt")
    def record_delivery_receipt(
        character_id: str, delivery_id: str, body: object = Body(), subject: str = authenticated
    ) -> dict:
        return outbox.receipt(
            character_id, subject, delivery_id, body_for("DeliveryReceipt", body), clock()
        )

    @app.get(DELIVERIES, operation_id="listDeliveryViews")
    def list_deliveries(
        character_id: str,
        reconciliation_status: Literal["none", "pending", "operator_review"] | None = None,
        after: str | None = Query(default=None, min_length=1),
        limit: int = Query(default=20, ge=1, le=100),
        subject: str = authenticated,
    ) -> dict:
        return outbox.list(character_id, subject, reconciliation_status, after, limit, clock())

    @app.get(DELIVERIES + "/{delivery_id}", operation_id="getDeliveryView")
    def get_delivery(character_id: str, delivery_id: str, subject: str = authenticated) -> dict:
        return outbox.detail(character_id, subject, delivery_id)

    @app.post(
        DELIVERIES + "/{delivery_id}/reconciliation", operation_id="recordDeliveryReconciliation"
    )
    def record_delivery_reconciliation(
        character_id: str,
        delivery_id: str,
        body: object = Body(),
        key: str | None = Header(default=None, alias="Idempotency-Key"),
        subject: str = authenticated,
    ) -> dict:
        if not key or len(key.encode()) > 512:
            raise ApplicationError(400, "invalid_idempotency_key")
        request = body_for("DeliveryReconciliation", body)
        return outbox.reconcile(character_id, subject, delivery_id, key, request, clock())

    return outbox
