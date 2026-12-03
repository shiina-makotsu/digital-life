import asyncio
from dataclasses import replace
from datetime import UTC, datetime, timedelta

import pytest

from digital_life.adapters.channels.models import utc_text
from digital_life.adapters.channels.ports import JsonReply
from digital_life.plugins.contract import (
    CallbackGateway,
    PluginBinding,
    PluginError,
    assess_receipt,
    begin_invocation,
    validate_manifest,
)
from digital_life.plugins.facts import SqliteVerifiedFacts

NOW = datetime(2026, 12, 3, 11, tzinfo=UTC)
ENDPOINT = "https://example.invalid/local-plugin/decide"
MANIFEST = {
    "manifest_version": 1,
    "plugin_id": "example.decision",
    "name": "Bounded decision fixture",
    "plugin_version": "1.2.0",
    "protocol": {"major": 1, "min_core_minor": 0},
    "capabilities": ["brain.decide"],
    "permissions": ["model.invoke"],
    "connection": {"mode": "callback", "url": ENDPOINT},
}
BINDING = PluginBinding(
    "example.decision",
    "original",
    4,
    frozenset(("roommate",)),
    frozenset(("brain.decide",)),
    frozenset(("model.invoke",)),
    conversations=frozenset(("private-friend",)),
    approved_callback_url=ENDPOINT,
)
REQUEST = {
    "invocation_id": "operation-1",
    "capability": "brain.decide",
    "character_id": "roommate",
    "conversation_id": "private-friend",
    "deadline_at": utc_text(NOW + timedelta(seconds=4)),
    "state_revision": 7,
    "input": {
        "trigger_event_id": "event-1",
        "candidate_ids": ["continue", "rest"],
        "memory_refs": [],
        "max_output_tokens": 32,
    },
}
RESULT = {
    "invocation_id": "operation-1",
    "capability": "brain.decide",
    "status": "succeeded",
    "output": {
        "decision": "select",
        "reason": "User had no urgent request.",
        "candidate_id": "rest",
    },
}


def assessment(invocation, response=RESULT, **kwargs):
    params = {
        "source_plugin_id": "example.decision",
        "source_connection_id": "original",
        "source_connection_revision": 4,
        "current_binding": BINDING,
        "current_runtime_epoch": 5,
        "current_state_revision": 7,
        "now": NOW + timedelta(seconds=2),
    }
    return assess_receipt(invocation, response, **{**params, **kwargs})


def test_compatible_core_api_manifest_requires_capability_permissions():
    manifest = {
        **MANIFEST,
        "capabilities": ["channel.inbound"],
        "permissions": ["channel.receive"],
        "connection": {"mode": "core_api"},
    }
    validate_manifest(manifest)
    with pytest.raises(PluginError, match="invalid_plugin_manifest"):
        validate_manifest({**manifest, "permissions": []})


def test_plugin_negotiates_api_major_and_minor_before_calls():
    for protocol in ({"major": 1, "min_core_minor": 2}, {"major": 2, "min_core_minor": 0}):
        with pytest.raises(PluginError, match="incompatible_plugin_version"):
            validate_manifest({**MANIFEST, "protocol": protocol})


def test_manifest_cannot_expand_deployment_callback_or_conversation():
    with pytest.raises(PluginError, match="plugin_scope_denied"):
        begin_invocation(
            BINDING, MANIFEST, {**REQUEST, "conversation_id": "group"}, runtime_epoch=5, now=NOW
        )
    with pytest.raises(PluginError, match="plugin_scope_denied"):
        begin_invocation(
            BINDING,
            {
                **MANIFEST,
                "connection": {"mode": "callback", "url": "https://example.invalid/other-plugin"},
            },
            REQUEST,
            runtime_epoch=5,
            now=NOW,
        )
    with pytest.raises(PluginError, match="plugin_disabled"):
        begin_invocation(
            replace(BINDING, enabled=False), MANIFEST, REQUEST, runtime_epoch=5, now=NOW
        )
    with pytest.raises(PluginError, match="plugin_deadline_elapsed"):
        begin_invocation(
            BINDING, MANIFEST, REQUEST, runtime_epoch=5, now=NOW + timedelta(seconds=4)
        )


def test_callback_validates_input_and_binds_live_reply():
    class FakeTransport:
        async def post(self, url, body, headers):
            assert url == ENDPOINT
            assert headers == {"Authorization": "Bearer scoped-test"}
            assert body == REQUEST
            return JsonReply(200, RESULT)

    callback = CallbackGateway(
        BINDING, MANIFEST, "scoped-test", clock=lambda: NOW, transport=FakeTransport()
    )
    invocation, answer = asyncio.run(callback.call(REQUEST, runtime_epoch=5))
    assert assessment(invocation, answer).destination == "current"
    with pytest.raises(PluginError, match="invalid_plugin_request"):
        asyncio.run(callback.call({**REQUEST, "input": {}}, runtime_epoch=5))
    with pytest.raises(PluginError, match="plugin_result_mismatch"):
        assessment(
            invocation, {**RESULT, "output": {**RESULT["output"], "candidate_id": "unknown"}}
        )


def test_timeout_after_valid_call_does_not_return_live_result():
    class UnresponsiveTransport:
        async def post(self, url, body, headers):
            raise TimeoutError

    callback = CallbackGateway(
        BINDING, MANIFEST, "scoped-test", clock=lambda: NOW, transport=UnresponsiveTransport()
    )
    with pytest.raises(PluginError, match="plugin_timeout"):
        asyncio.run(callback.call(REQUEST, runtime_epoch=5))


def test_old_epoch_late_or_disconnected_results_need_separate_evidence(tmp_path):
    invocation = begin_invocation(BINDING, MANIFEST, REQUEST, runtime_epoch=5, now=NOW)
    assert assessment(invocation, current_runtime_epoch=6).destination == "review"
    assert assessment(invocation, now=NOW + timedelta(seconds=4)).destination == "review"
    assert assessment(invocation, current_state_revision=8).destination == "review"
    assert (
        assessment(invocation, current_binding=replace(BINDING, enabled=False)).destination
        == "review"
    )
    with pytest.raises(PluginError, match="plugin_receipt_binding_mismatch"):
        assessment(invocation, source_connection_id="different")
    with pytest.raises(PluginError, match="plugin_receipt_binding_mismatch"):
        assessment(invocation, source_connection_revision=5)
    fact = assessment(
        invocation,
        current_runtime_epoch=6,
        independently_verified=lambda source, receipt: "observed-fact-1",
    )
    assert fact.destination == "external_fact" and fact.evidence_id == "observed-fact-1"
    path = tmp_path / "verified-facts.sqlite"
    assert SqliteVerifiedFacts(path).record(invocation, fact) is True
    assert SqliteVerifiedFacts(path).record(invocation, fact) is False
    with pytest.raises(PluginError, match="plugin_fact_not_verified"):
        SqliteVerifiedFacts(path).record(invocation, assessment(invocation))
