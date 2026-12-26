"""Pydantic request/response schemas for the local FastAPI API."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field


class Launch(BaseModel):
    source: Literal["fast_track", "neetcode_150", "all"] = "fast_track"
    launch: Literal["one", "full", "extra", "mock"] | None = None
    presented_refs: list[str] | None = None


class CreateSessionRequest(Launch):
    mode: Literal["greeting", "learning", "practicing", "reviewing", "simulating"] = (
        "greeting"
    )
    pattern_id: str | None = None
    quest_id: str | None = None
    blind_mode: bool = False
    time_budget_mins: int | None = Field(default=None, ge=5, le=180)


class UpdateSessionModeRequest(Launch):
    mode: Literal["greeting", "learning", "practicing", "reviewing", "simulating"]
    pattern_id: str | None = None
    quest_id: str | None = None
    blind_mode: bool | None = None
    time_budget_mins: int | None = Field(default=None, ge=5, le=180)


class ChatTurnRequest(Launch):
    attempt_key: str | None = None
    assistance: bool = False  # no effect: an old browser tab can still send it
    message: str = Field(..., min_length=1, max_length=20_000)
    turn_id: str | None = None
    enable_thinking: bool | None = None


class CreateAttemptRequest(BaseModel):
    quest_id: str = Field(..., min_length=1)
    session_id: str | None = None
    source: Literal["fast_track", "neetcode_150", "all"] = "fast_track"
    saved_solution_visible: bool = True


class FinishAttemptRequest(BaseModel):
    outcome: Literal["progressed", "shaky", "missed", "self_reported"]


class RecordSolveRequest(BaseModel):
    quest_id: str = Field(..., min_length=1)
    success: bool = True
    time_minutes: int | None = Field(default=None, ge=0, le=600)
    hints_used: int = Field(default=0, ge=0, le=50)
    source: str = "fast_track"


class RecordReviewRequest(BaseModel):
    session_id: str | None = None
    quest_id: str = Field(..., min_length=1)
    success: bool = True
    hints_used: int = Field(default=0, ge=0, le=50)
    next_review_in_days: int | None = Field(default=None, ge=0, le=365)


class RescheduleReviewRequest(BaseModel):
    quest_id: str = Field(..., min_length=1)
    days_from_now: int = Field(..., ge=0, le=365)


class UpdateInterviewDateRequest(BaseModel):
    interview_date: str | None = Field(
        default=None, description="ISO YYYY-MM-DD or null to clear"
    )


class SaveSolutionRequest(BaseModel):
    session_id: str | None = None
    content: str = Field(..., max_length=200_000)


class RunSolutionRequest(BaseModel):
    scratch: bool = False
    trace: bool = False
    session_id: str | None = None
    attempt_id: str | None = None
    code: str = Field(..., max_length=200_000)


class CompleteCodeRequest(BaseModel):
    session_id: str | None = None
    code: str = Field(..., max_length=200_000)
    line: int = Field(..., ge=1, le=50_000)
    column: int = Field(..., ge=0, le=10_000)


class CreateTakeawayRequest(BaseModel):
    takeaway: str = Field(..., min_length=1, max_length=1000)
    pitfall: str | None = Field(default=None, max_length=1000)
    session_id: str | None = None


class RecordDrillRequest(BaseModel):
    session_id: str | None = None
    pattern_id: str = Field(..., min_length=1)
    correct: bool
    quest_id: str | None = None
