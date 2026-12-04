from dataclasses import dataclass
from datetime import datetime
from typing import Literal

MemoryKind = Literal["episode", "fact", "trigger"]
EvidenceKind = Literal["observed", "confirmed", "hypothesis"]


@dataclass(frozen=True)
class MemoryScope:
    character_id: str
    subject_id: str
    channel_id: str
    conversation_id: str


@dataclass(frozen=True)
class MemoryDraft:
    sources: tuple[str, ...]
    summary: str
    kind: MemoryKind = "episode"
    evidence_kind: EvidenceKind = "observed"
    next_step: str | None = None
    project_id: str | None = None
    project_label: str | None = None
    project_version: int | None = None
    fact_key: str | None = None
    summarizer_version: str = "fixture-v1"


@dataclass(frozen=True)
class MemoryReference:
    record_id: str
    revision: int


@dataclass(frozen=True)
class CueReference:
    event_id: str
    revision: int


@dataclass(frozen=True)
class BoundMemory:
    scope: MemoryScope
    scope_revision: int
    purpose: str
    records: tuple[MemoryReference, ...]
    cue: CueReference | None = None


@dataclass(frozen=True)
class MemoryRecord:
    reference: MemoryReference
    sources: tuple[str, ...]
    summary: str
    project_id: str | None
    project_label: str | None
    project_version: int | None
    evidence_kind: EvidenceKind
    next_step: str | None
    valid_from: datetime


@dataclass(frozen=True)
class MemoryCue:
    phrase: str
    project_id: str | None = None
    project_version: int | None = None


@dataclass(frozen=True)
class RecallChoice:
    action: Literal["inspect_project", "clarify", "wait"]
    records: tuple[MemoryRecord, ...] = ()
