"""Plugin negotiation and the split between live results and verified late facts."""

import asyncio
import json
from collections.abc import Callable
from copy import deepcopy
from dataclasses import dataclass, field
from datetime import datetime
from importlib.resources import files
from typing import Literal
from urllib.parse import urlsplit

from jsonschema import Draft202012Validator, FormatChecker

from digital_life.adapters.channels.models import (
    ChannelError,
    Clock,
    JsonObject,
    instant,
    utc_clock,
)
from digital_life.adapters.channels.ports import HttpJsonTransport, JsonTransport, service_endpoint

PROTOCOL_MAJOR = 1
CORE_PROTOCOL_MINOR = 0


class PluginError(RuntimeError):
    """A plugin request or response could not be admitted."""

    def __init__(self, code: str):
        self.code = code
        super().__init__(code)


def _load(name: str) -> dict:
    package = files("digital_life.plugins").joinpath("schemas", name)
    return json.loads(package.read_text(encoding="utf-8"))


_MANIFEST_SCHEMA = _load("plugin-manifest.v1.schema.json")
_ENVELOPE_SCHEMA = _load("plugin-invocation.v1.schema.json")
_VALIDATORS = {
    "manifest": Draft202012Validator(_MANIFEST_SCHEMA, format_checker=FormatChecker()),
    **{
        direction: Draft202012Validator(
            {"$defs": _ENVELOPE_SCHEMA["$defs"], "$ref": f"#/$defs/{direction}"},
            format_checker=FormatChecker(),
        )
        for direction in ("request", "response")
    },
}


def validate_manifest(manifest: JsonObject, *, core_minor: int = CORE_PROTOCOL_MINOR) -> None:
    protocol = manifest.get("protocol")
    if (
        isinstance(protocol, dict)
        and type(protocol.get("major")) is int
        and protocol["major"] != PROTOCOL_MAJOR
    ):
        raise PluginError("incompatible_plugin_version")
    if not _VALIDATORS["manifest"].is_valid(manifest):
        raise PluginError("invalid_plugin_manifest")
    if protocol["min_core_minor"] > core_minor:
        raise PluginError("incompatible_plugin_version")
    config = manifest["connection"]
    if config["mode"] == "callback":
        try:
            endpoint = service_endpoint(config["url"])
        except ValueError:
            raise PluginError("invalid_callback_url") from None
        if urlsplit(endpoint).scheme != "https":
            raise PluginError("invalid_callback_url")


@dataclass(frozen=True)
class PluginBinding:
    """Values supplied by the authorized deployment, separate from a plugin manifest."""

    plugin_id: str
    connection_id: str
    connection_revision: int
    characters: frozenset[str]
    capabilities: frozenset[str]
    permissions: frozenset[str]
    conversations: frozenset[str] = frozenset()
    memory_scopes: frozenset[str] = frozenset()
    approved_callback_url: str | None = None
    enabled: bool = True

    def check_manifest(self, manifest: JsonObject) -> None:
        validate_manifest(manifest)
        if (
            manifest["plugin_id"] != self.plugin_id
            or not self.connection_id
            or self.connection_revision <= 0
            or not self.capabilities.issuperset(manifest["capabilities"])
            or not self.permissions.issuperset(manifest["permissions"])
        ):
            raise PluginError("plugin_scope_denied")
        connection = manifest["connection"]
        if connection["mode"] == "callback" and self.approved_callback_url != connection["url"]:
            raise PluginError("plugin_scope_denied")


@dataclass(frozen=True)
class Invocation:
    plugin_id: str
    connection_id: str
    connection_revision: int
    runtime_epoch: int
    request: JsonObject = field(repr=False)
    deadline: datetime


def begin_invocation(
    binding: PluginBinding,
    manifest: JsonObject,
    request: JsonObject,
    *,
    runtime_epoch: int,
    now: datetime,
) -> Invocation:
    binding.check_manifest(manifest)
    if not binding.enabled:
        raise PluginError("plugin_disabled")
    if not _VALIDATORS["request"].is_valid(request) or runtime_epoch < 1:
        raise PluginError("invalid_plugin_request")
    if (
        manifest["connection"]["mode"] != "callback"
        or request["capability"] not in manifest["capabilities"]
        or request["character_id"] not in binding.characters
        or (
            request.get("conversation_id") is not None
            and request["conversation_id"] not in binding.conversations
        )
        or (
            request["capability"] == "memory.search"
            and request["input"]["scope_key"] not in binding.memory_scopes
        )
    ):
        raise PluginError("plugin_scope_denied")
    deadline = instant(request["deadline_at"])
    if now >= deadline:
        raise PluginError("plugin_deadline_elapsed")
    return Invocation(
        binding.plugin_id,
        binding.connection_id,
        binding.connection_revision,
        runtime_epoch,
        deepcopy(request),
        deadline,
    )


def _match_output(request: JsonObject, response: JsonObject) -> None:
    if response["status"] != "succeeded":
        return
    original, output = request["input"], response["output"]
    capability = request["capability"]
    if capability == "hand.execute" and output["action_id"] != request["action_id"]:
        raise PluginError("plugin_result_mismatch")
    if capability == "world.activity" and (
        output["activity_id"] != original["activity_id"]
        or output["world_revision"] < original["world_revision"]
    ):
        raise PluginError("plugin_result_mismatch")
    if capability in ("brain.react", "vision.perceive", "audio.transcribe") and (
        "observation_revision" in original
        and output.get("observation_revision") != original["observation_revision"]
    ):
        raise PluginError("plugin_result_mismatch")
    if (
        capability == "brain.decide"
        and output["decision"] == "select"
        and (output["candidate_id"] not in original["candidate_ids"])
    ):
        raise PluginError("plugin_result_mismatch")
    if capability == "memory.search" and len(output["matches"]) > original["limit"]:
        raise PluginError("plugin_result_mismatch")


@dataclass(frozen=True)
class ReceiptAssessment:
    destination: Literal["current", "external_fact", "review"]
    result: JsonObject = field(repr=False)
    evidence_id: str | None = None


def assess_receipt(
    invocation: Invocation,
    receipt: JsonObject,
    *,
    source_plugin_id: str,
    source_connection_id: str,
    source_connection_revision: int,
    current_binding: PluginBinding | None,
    current_runtime_epoch: int,
    now: datetime,
    current_state_revision: int | None = None,
    independently_verified: Callable[[Invocation, JsonObject], str | None] | None = None,
) -> ReceiptAssessment:
    if (
        invocation.plugin_id != source_plugin_id
        or invocation.connection_id != source_connection_id
        or invocation.connection_revision != source_connection_revision
        or not _VALIDATORS["response"].is_valid(receipt)
        or invocation.request["invocation_id"] != receipt["invocation_id"]
        or invocation.request["capability"] != receipt["capability"]
    ):
        raise PluginError("plugin_receipt_binding_mismatch")
    _match_output(invocation.request, receipt)
    original = invocation.request
    if (
        current_binding is not None
        and current_binding.enabled
        and current_binding.plugin_id == invocation.plugin_id
        and current_binding.connection_id == invocation.connection_id
        and current_binding.connection_revision == invocation.connection_revision
        and receipt["capability"] in current_binding.capabilities
        and original["character_id"] in current_binding.characters
        and (
            original.get("conversation_id") is None
            or original["conversation_id"] in current_binding.conversations
        )
        and (
            original["capability"] != "memory.search"
            or original["input"]["scope_key"] in current_binding.memory_scopes
        )
        and invocation.runtime_epoch == current_runtime_epoch
        and now < invocation.deadline
        and (
            original.get("state_revision") is None
            or original["state_revision"] == current_state_revision
        )
    ):
        return ReceiptAssessment("current", deepcopy(receipt))
    # Late claims cannot modify character state. Only the deployment's independent
    # evidence registrar may return a stable source ID for its fact ledger.
    evidence = independently_verified(invocation, receipt) if independently_verified else None
    if evidence:
        return ReceiptAssessment("external_fact", deepcopy(receipt), evidence)
    return ReceiptAssessment("review", deepcopy(receipt))


@dataclass(frozen=True)
class CallbackGateway:
    """Send only to an operator-approved HTTPS connector and respect its deadline."""

    binding: PluginBinding
    manifest: JsonObject
    token: str = field(repr=False)
    clock: Clock = utc_clock
    transport: JsonTransport = field(default_factory=HttpJsonTransport)

    def __post_init__(self) -> None:
        self.binding.check_manifest(self.manifest)
        if not self.token or any(value.isspace() for value in self.token):
            raise ValueError("a configured plugin credential is required")
        object.__setattr__(self, "manifest", deepcopy(self.manifest))

    async def call(
        self, request: JsonObject, *, runtime_epoch: int
    ) -> tuple[Invocation, JsonObject]:
        invocation = begin_invocation(
            self.binding, self.manifest, request, runtime_epoch=runtime_epoch, now=self.clock()
        )
        try:
            remaining_seconds = (invocation.deadline - self.clock()).total_seconds()
            if remaining_seconds <= 0:
                raise PluginError("plugin_deadline_elapsed")
            async with asyncio.timeout(remaining_seconds):
                response = await self.transport.post(
                    self.binding.approved_callback_url,
                    invocation.request,
                    {"Authorization": f"Bearer {self.token}"},
                )
        except TimeoutError:
            raise PluginError("plugin_timeout") from None
        except (OSError, ChannelError):
            raise PluginError("plugin_unavailable") from None
        if response.status != 200:
            raise PluginError("plugin_unavailable")
        receipt = response.payload
        if (
            not _VALIDATORS["response"].is_valid(receipt)
            or receipt["invocation_id"] != invocation.request["invocation_id"]
            or receipt["capability"] != invocation.request["capability"]
        ):
            raise PluginError("plugin_receipt_binding_mismatch")
        _match_output(invocation.request, receipt)
        return invocation, receipt
