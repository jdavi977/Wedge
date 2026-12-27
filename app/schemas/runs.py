from __future__ import annotations

from datetime import datetime
from enum import Enum
from typing import Dict, List, Literal, Optional

from pydantic import BaseModel, Field, computed_field

from app.config.constants import LOW_SIGNAL_CANDIDATE_THRESHOLD

SourceLiteral = Literal["youtube", "appstore"]
RunStatus = Literal["pending", "preflight_ready", "running", "done", "failed"]


class FailureReason(str, Enum):
    server_restart = "server_restart"
    sources_below_threshold = "sources_below_threshold"
    internal_error = "internal_error"


class RunCreate(BaseModel):
    idea: str = Field(min_length=1)


class Competitor(BaseModel):
    source: SourceLiteral
    url: str = Field(min_length=1)
    name: str = Field(min_length=1)
    identifier: str = Field(min_length=1)


class RunApprove(BaseModel):
    competitors: List[Competitor] = Field(min_length=1)
    acknowledged_low_signal: Optional[bool] = None


class Quote(BaseModel):
    quote_id: str = Field(min_length=1)
    source: SourceLiteral
    source_id: str = Field(min_length=1)
    text_redacted: str
    like_count: int = Field(ge=0)


class PainItem(BaseModel):
    source: SourceLiteral
    source_id: str = Field(min_length=1)
    text: str = Field(min_length=1)
    quote_ids: List[str] = Field(min_length=1)


class SourceMetadata(BaseModel):
    """What extraction is told about a source. Leaves out the idea on purpose."""

    source: SourceLiteral
    source_id: str = Field(min_length=1)
    title: Optional[str] = None


class GapItem(BaseModel):
    gap_id: str = Field(min_length=1)
    gap: str = Field(min_length=1)
    spread: int = Field(ge=0)
    competitors_present: List[str] = Field(default_factory=list)
    evidence_quote_ids: List[str] = Field(min_length=2)


class Coverage(BaseModel):
    quotes_retrieved: int = Field(ge=0)
    quotes_cited: int = Field(ge=0)
    citation_ratio: float = Field(ge=0.0, le=1.0)


class FailedSource(BaseModel):
    source: SourceLiteral
    name: str = Field(min_length=1)
    reason: str = Field(min_length=1)


class PartialSources(BaseModel):
    """Which sources failed on a run that still completed."""

    failed: List[FailedSource] = Field(default_factory=list)
    succeeded_count: int = Field(ge=0)
    total_count: int = Field(ge=0)


class PreflightResult(BaseModel):
    candidates: List[Competitor]

    @computed_field  # type: ignore[prop-decorator]
    @property
    def no_sources(self) -> bool:
        return len(self.candidates) == 0

    @computed_field  # type: ignore[prop-decorator]
    @property
    def low_signal(self) -> bool:
        """Some candidates were found, but few enough that the user must acknowledge it."""
        return 0 < len(self.candidates) < LOW_SIGNAL_CANDIDATE_THRESHOLD


class RunCreateResponse(BaseModel):
    run_id: str
    status: RunStatus
    preflight: PreflightResult


class RunStateResponse(BaseModel):
    """A run at any stage. Result fields stay empty until it is done."""

    run_id: str
    idea: str
    status: RunStatus
    created_at: datetime
    updated_at: datetime
    competitors: List[Competitor] = Field(default_factory=list)
    quotes: Dict[str, Quote] = Field(default_factory=dict)
    gaps: List[GapItem] = Field(default_factory=list)
    coverage: Optional[Coverage] = None
    partial_sources: Optional[PartialSources] = None
    failure_reason: Optional[str] = None


class RunFeedItem(BaseModel):
    run_id: str
    idea: str
    completed_at: datetime
