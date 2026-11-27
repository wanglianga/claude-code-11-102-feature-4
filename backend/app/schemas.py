from __future__ import annotations

from datetime import datetime
from decimal import Decimal

from pydantic import BaseModel, Field, field_validator

from .constants import MODE_SPLIT, MODE_WHOLE


class LoginRequest(BaseModel):
    username: str = Field(min_length=1, max_length=80)
    password: str = Field(min_length=1, max_length=200)


class ScoreItemInput(BaseModel):
    point_key: str = Field(min_length=1, max_length=20)
    score: Decimal | None = None
    comment: str | None = None


class DraftRequest(BaseModel):
    items: list[ScoreItemInput]

    @field_validator("items")
    @classmethod
    def items_bounded(cls, value: list[ScoreItemInput]) -> list[ScoreItemInput]:
        if len(value) > 32:
            raise ValueError("评分项过多")
        return value


class SubmitRequest(BaseModel):
    items: list[ScoreItemInput]

    @field_validator("items")
    @classmethod
    def items_bounded(cls, value: list[ScoreItemInput]) -> list[ScoreItemInput]:
        if len(value) > 32:
            raise ValueError("评分项过多")
        return value


class DispatchRequest(BaseModel):
    mode: str
    point_keys: list[str] | None = None

    @field_validator("mode")
    @classmethod
    def mode_valid(cls, value: str) -> str:
        if value not in {MODE_WHOLE, MODE_SPLIT}:
            raise ValueError("派发模式只能是整卷双评或拆点评阅")
        return value


class AssignTaskRequest(BaseModel):
    reviewer_user_id: int


class AssignAdjudicatorRequest(BaseModel):
    adjudicator_user_id: int


class CancelTaskRequest(BaseModel):
    reason: str = Field(min_length=3, max_length=300)


class AdjudicationRequest(BaseModel):
    final_score: Decimal
    reason: str = Field(min_length=5, max_length=2000)


class PublishRequest(BaseModel):
    explanation: str = Field(min_length=10, max_length=2000)
    expected_snapshot_hash: str | None = Field(default=None, max_length=80)


class QualificationRequest(BaseModel):
    user_id: int
    subject_id: int
    point_key: str
    capability: str = "REVIEW"

    @field_validator("capability")
    @classmethod
    def capability_valid(cls, value: str) -> str:
        if value not in {"REVIEW", "ADJUDICATE"}:
            raise ValueError("资格类型只能是 REVIEW 或 ADJUDICATE")
        return value


class RevokeQualificationRequest(BaseModel):
    reason: str = Field(min_length=3, max_length=300)


# ---------------------------------------------------------------------------
# 成绩复核 / 受控查卷
# ---------------------------------------------------------------------------
RECHECK_ISSUE_TYPES = {"MISSED_SCORING", "SUM_ERROR", "MATERIAL_OWNERSHIP"}


class RecheckIssueInput(BaseModel):
    issue_type: str
    issue_key: str = Field(min_length=2, max_length=120)
    page_no: int | None = Field(default=None, ge=1, le=999)
    point_key: str | None = Field(default=None, max_length=20)
    detail: str = Field(min_length=5, max_length=1000)

    @field_validator("issue_type")
    @classmethod
    def type_valid(cls, value: str) -> str:
        if value not in RECHECK_ISSUE_TYPES:
            raise ValueError("争点类型只能是漏评、加总错误或材料归属问题")
        return value


class RecheckApplicationRequest(BaseModel):
    script_id: int
    reason: str = Field(min_length=5, max_length=1000)
    issues: list[RecheckIssueInput] = Field(min_length=1, max_length=20)


class SupplementRequest(BaseModel):
    issue_key: str = Field(min_length=2, max_length=120)
    content: str = Field(min_length=2, max_length=1000)
    evidence_ref: str | None = Field(default=None, max_length=200)


class WithdrawRequest(BaseModel):
    reason: str = Field(min_length=3, max_length=300)


class RejectApplicationRequest(BaseModel):
    reason: str = Field(min_length=3, max_length=500)


class IssueReviewRequest(BaseModel):
    action: str
    note: str = Field(min_length=3, max_length=1000)
    boundary_note: str | None = Field(default=None, max_length=1000)
    evidence_note: str | None = Field(default=None, max_length=500)

    @field_validator("action")
    @classmethod
    def action_valid(cls, value: str) -> str:
        if value not in {"UPHELD", "REJECTED", "EVIDENCE_PENDING", "UNDER_REVIEW"}:
            raise ValueError("核查动作只能是 UPHELD / REJECTED / EVIDENCE_PENDING / UNDER_REVIEW")
        return value


class CorrectionRequest(BaseModel):
    new_score: Decimal | None = None
    reason: str = Field(min_length=5, max_length=1000)
    is_simulation: bool = False


class CorrectionApprovalRequest(BaseModel):
    approve: bool
    note: str = Field(min_length=3, max_length=500)


class ReplyIssueItem(BaseModel):
    issue_id: int
    conclusion: str = Field(min_length=2, max_length=1000)


class IssueReplyRequest(BaseModel):
    summary: str = Field(min_length=5, max_length=1500)
    issue_items: list[ReplyIssueItem] = Field(min_length=1)


class ScheduleSessionRequest(BaseModel):
    scheduled_at: datetime
    duration_minutes: int = Field(default=30, ge=5, le=240)


class MarkIssueRequest(BaseModel):
    page_no: int = Field(ge=1, le=999)
    issue_id: int


class ErratumRequest(BaseModel):
    page_no: int = Field(ge=1, le=999)
    description: str = Field(min_length=5, max_length=1000)


class ProxyGrantRequest(BaseModel):
    agent_user_id: int
    expires_at: datetime


class AnomalyResolveRequest(BaseModel):
    result_note: str = Field(min_length=3, max_length=500)


class RuleVersionRequest(BaseModel):
    reason: str = Field(min_length=3, max_length=500)
