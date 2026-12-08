from dataclasses import dataclass
from datetime import datetime
from typing import Literal

MemoryKind = Literal["episode", "fact", "trigger"]
EvidenceKind = Literal["observed", "confirmed", "hypothesis"]
MemoryCategory = Literal["project", "preference", "behavior"]
PlanState = Literal["active", "paused", "cancelled"]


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
    person_id: str | None = None
    category: MemoryCategory | None = None
    memory_value: str | None = None
    plan_state: PlanState = "active"
    resume_at: datetime | None = None
    effective_until: datetime | None = None
    evidence_at: datetime | None = None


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
    person_id: str | None = None
    category: MemoryCategory | None = None
    plan_state: PlanState = "active"
    resume_at: datetime | None = None


@dataclass(frozen=True)
class MemoryCue:
    phrase: str
    project_id: str | None = None
    project_version: int | None = None
    person_id: str | None = None
    attachment_name: str | None = None


@dataclass(frozen=True)
class RecallChoice:
    action: Literal["inspect_project", "clarify", "wait"]
    records: tuple[MemoryRecord, ...] = ()
