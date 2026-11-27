from __future__ import annotations

from datetime import datetime
from decimal import Decimal

from sqlalchemy import (
    Boolean,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .db import Base


# ---------------------------------------------------------------------------
# identity schema — candidate identity is kept apart from review materials
# ---------------------------------------------------------------------------
class Person(Base):
    __tablename__ = "persons"
    __table_args__ = {"schema": "identity"}

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    full_name: Mapped[str] = mapped_column(String(80), nullable=False)
    note: Mapped[str | None] = mapped_column(String(200))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    users: Mapped[list["User"]] = relationship(back_populates="person")


class User(Base):
    __tablename__ = "users"
    __table_args__ = {"schema": "identity"}

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    username: Mapped[str] = mapped_column(String(80), nullable=False, unique=True)
    display_name: Mapped[str] = mapped_column(String(80), nullable=False)
    role: Mapped[str] = mapped_column(String(40), nullable=False)
    capabilities: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    person_id: Mapped[int] = mapped_column(ForeignKey("identity.persons.id"), nullable=False)
    password_hash: Mapped[str] = mapped_column(String(300), nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    person: Mapped[Person] = relationship(back_populates="users")


class CandidateProfile(Base):
    __tablename__ = "candidates"
    __table_args__ = {"schema": "identity"}

    user_id: Mapped[int] = mapped_column(ForeignKey("identity.users.id"), primary_key=True)
    candidate_no: Mapped[str] = mapped_column(String(60), nullable=False, unique=True)
    full_name: Mapped[str] = mapped_column(String(80), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class CandidateIdentityMap(Base):
    """script_id lives in review.scripts but is intentionally not a FK across schemas.

    Only the publication release service and the candidate self-query read this
    table; reviewer and dispatcher endpoints never join it.
    """

    __tablename__ = "candidate_identity_map"
    __table_args__ = {"schema": "identity"}

    script_id: Mapped[int] = mapped_column(Integer, primary_key=True)
    candidate_user_id: Mapped[int] = mapped_column(ForeignKey("identity.users.id"), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


# ---------------------------------------------------------------------------
# review schema
# ---------------------------------------------------------------------------
class Subject(Base):
    __tablename__ = "subjects"
    __table_args__ = {"schema": "review"}

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    code: Mapped[str] = mapped_column(String(40), nullable=False, unique=True)
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    description: Mapped[str | None] = mapped_column(Text)


class Rubric(Base):
    __tablename__ = "rubrics"
    __table_args__ = {"schema": "review"}

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    subject_id: Mapped[int] = mapped_column(ForeignKey("review.subjects.id"), nullable=False)
    code: Mapped[str] = mapped_column(String(60), nullable=False, unique=True)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    diff_threshold: Mapped[Decimal] = mapped_column(Numeric(4, 2), nullable=False, default=Decimal("2"))
    description: Mapped[str | None] = mapped_column(Text)

    subject: Mapped[Subject] = relationship()
    points: Mapped[list["RubricPoint"]] = relationship(back_populates="rubric", order_by="RubricPoint.ordinal")


class RubricPoint(Base):
    __tablename__ = "rubric_points"
    __table_args__ = (
        UniqueConstraint("rubric_id", "point_key", name="uq_rubric_point_key"),
        {"schema": "review"},
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    rubric_id: Mapped[int] = mapped_column(ForeignKey("review.rubrics.id"), nullable=False)
    point_key: Mapped[str] = mapped_column(String(20), nullable=False)
    title: Mapped[str] = mapped_column(String(120), nullable=False)
    criteria: Mapped[str] = mapped_column(Text, nullable=False)
    max_score: Mapped[Decimal] = mapped_column(Numeric(6, 2), nullable=False)
    step: Mapped[Decimal] = mapped_column(Numeric(4, 2), nullable=False)
    estimated_minutes: Mapped[int] = mapped_column(Integer, nullable=False, default=5)
    ordinal: Mapped[int] = mapped_column(Integer, nullable=False, default=1)

    rubric: Mapped[Rubric] = relationship(back_populates="points")


class Script(Base):
    __tablename__ = "scripts"
    __table_args__ = {"schema": "review"}

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    script_code: Mapped[str] = mapped_column(String(60), nullable=False, unique=True)
    subject_id: Mapped[int] = mapped_column(ForeignKey("review.subjects.id"), nullable=False)
    rubric_id: Mapped[int] = mapped_column(ForeignKey("review.rubrics.id"), nullable=False)
    answer_text: Mapped[str] = mapped_column(Text, nullable=False)
    answer_excerpts: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    status: Mapped[str] = mapped_column(String(30), nullable=False, default="REVIEWING")
    score_revision: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    subject: Mapped[Subject] = relationship()
    rubric: Mapped[Rubric] = relationship()


class ReviewerQualification(Base):
    __tablename__ = "reviewer_qualifications"
    __table_args__ = (
        UniqueConstraint("user_id", "subject_id", "point_key", "capability", name="uq_qualification"),
        {"schema": "review"},
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("identity.users.id"), nullable=False)
    subject_id: Mapped[int] = mapped_column(ForeignKey("review.subjects.id"), nullable=False)
    point_key: Mapped[str] = mapped_column(String(20), nullable=False)
    capability: Mapped[str] = mapped_column(String(20), nullable=False, default="REVIEW")
    granted_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    revoked_reason: Mapped[str | None] = mapped_column(String(300))
    created_by: Mapped[int | None] = mapped_column(ForeignKey("identity.users.id"))


class DispatchPlan(Base):
    __tablename__ = "dispatch_plans"
    __table_args__ = (
        UniqueConstraint("script_id", "generation", name="uq_plan_generation"),
        {"schema": "review"},
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    script_id: Mapped[int] = mapped_column(ForeignKey("review.scripts.id"), nullable=False)
    mode: Mapped[str] = mapped_column(String(30), nullable=False)
    generation: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="ACTIVE")
    created_by: Mapped[int] = mapped_column(ForeignKey("identity.users.id"), nullable=False)
    estimate_snapshot: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class Task(Base):
    __tablename__ = "tasks"
    __table_args__ = (
        UniqueConstraint("plan_id", "task_no", name="uq_plan_task_no"),
        Index(
            "uq_task_whole_slot",
            "plan_id",
            "slot",
            unique=True,
            postgresql_where=text("status <> 'CANCELLED' AND mode = 'WHOLE_SCRIPT'"),
        ),
        Index(
            "uq_task_split_slot",
            "plan_id",
            "point_key",
            "slot",
            unique=True,
            postgresql_where=text("status <> 'CANCELLED' AND mode = 'SPLIT_POINTS'"),
        ),
        {"schema": "review"},
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    plan_id: Mapped[int] = mapped_column(ForeignKey("review.dispatch_plans.id"), nullable=False)
    script_id: Mapped[int] = mapped_column(ForeignKey("review.scripts.id"), nullable=False)
    task_no: Mapped[int] = mapped_column(Integer, nullable=False)
    mode: Mapped[str] = mapped_column(String(30), nullable=False)
    slot: Mapped[str] = mapped_column(String(2), nullable=False)
    point_key: Mapped[str | None] = mapped_column(String(20))
    covered_point_keys: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    status: Mapped[str] = mapped_column(String(30), nullable=False, default="OPEN")
    reviewer_user_id: Mapped[int | None] = mapped_column(ForeignKey("identity.users.id"))
    draft_items: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    estimated_minutes: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    assigned_by: Mapped[int | None] = mapped_column(ForeignKey("identity.users.id"))
    assigned_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    claimed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    draft_saved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    submitted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    cancelled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    cancelled_by: Mapped[int | None] = mapped_column(ForeignKey("identity.users.id"))
    cancel_reason: Mapped[str | None] = mapped_column(String(300))
    replaces_task_id: Mapped[int | None] = mapped_column(ForeignKey("review.tasks.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    script: Mapped[Script] = relationship(foreign_keys=[script_id])
    plan: Mapped[DispatchPlan] = relationship()


class TaskCoverage(Base):
    """DB-level guarantee that one person never covers the same point twice.

    Rows exist only while the covering task is active (claimed / drafted /
    submitted).  A unique violation is translated into a 409 response.
    """

    __tablename__ = "task_coverages"
    __table_args__ = (
        UniqueConstraint("plan_id", "point_key", "person_id", name="uq_coverage_person"),
        UniqueConstraint("task_id", "point_key", name="uq_coverage_task_point"),
        {"schema": "review"},
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    plan_id: Mapped[int] = mapped_column(ForeignKey("review.dispatch_plans.id"), nullable=False)
    task_id: Mapped[int] = mapped_column(ForeignKey("review.tasks.id"), nullable=False)
    point_key: Mapped[str] = mapped_column(String(20), nullable=False)
    person_id: Mapped[int] = mapped_column(ForeignKey("identity.persons.id"), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class Submission(Base):
    __tablename__ = "submissions"
    __table_args__ = {"schema": "review"}

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    task_id: Mapped[int] = mapped_column(ForeignKey("review.tasks.id"), nullable=False, unique=True)
    script_id: Mapped[int] = mapped_column(ForeignKey("review.scripts.id"), nullable=False)
    reviewer_user_id: Mapped[int] = mapped_column(ForeignKey("identity.users.id"), nullable=False)
    reviewer_person_id: Mapped[int] = mapped_column(ForeignKey("identity.persons.id"), nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="VALID")
    void_reason: Mapped[str | None] = mapped_column(String(300))
    voided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    submitted_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    task: Mapped[Task] = relationship()
    items: Mapped[list["SubmissionItem"]] = relationship(back_populates="submission")


class SubmissionItem(Base):
    __tablename__ = "submission_items"
    __table_args__ = (
        UniqueConstraint("submission_id", "point_key", name="uq_submission_point"),
        {"schema": "review"},
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    submission_id: Mapped[int] = mapped_column(ForeignKey("review.submissions.id"), nullable=False)
    point_key: Mapped[str] = mapped_column(String(20), nullable=False)
    score: Mapped[Decimal] = mapped_column(Numeric(8, 4), nullable=False)
    comment: Mapped[str] = mapped_column(Text, nullable=False)

    submission: Mapped[Submission] = relationship(back_populates="items")


class Dispute(Base):
    __tablename__ = "disputes"
    __table_args__ = (
        Index(
            "uq_dispute_active_point",
            "script_id",
            "point_key",
            unique=True,
            postgresql_where=text("status IN ('OPEN', 'ASSIGNED', 'ADJUDICATED')"),
        ),
        Index(
            "uq_dispute_active_adjudicator_person",
            "adjudicator_person_id",
            unique=True,
            postgresql_where=text("status = 'ASSIGNED' AND adjudicator_person_id IS NOT NULL"),
        ),
        {"schema": "review"},
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    script_id: Mapped[int] = mapped_column(ForeignKey("review.scripts.id"), nullable=False)
    point_key: Mapped[str] = mapped_column(String(20), nullable=False)
    submission_a_id: Mapped[int] = mapped_column(ForeignKey("review.submissions.id"), nullable=False)
    submission_b_id: Mapped[int] = mapped_column(ForeignKey("review.submissions.id"), nullable=False)
    score_a: Mapped[Decimal] = mapped_column(Numeric(8, 4), nullable=False)
    score_b: Mapped[Decimal] = mapped_column(Numeric(8, 4), nullable=False)
    diff: Mapped[Decimal] = mapped_column(Numeric(8, 4), nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="OPEN")
    adjudicator_user_id: Mapped[int | None] = mapped_column(ForeignKey("identity.users.id"))
    adjudicator_person_id: Mapped[int | None] = mapped_column(ForeignKey("identity.persons.id"))
    assigned_by: Mapped[int | None] = mapped_column(ForeignKey("identity.users.id"))
    assigned_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    final_score: Mapped[Decimal | None] = mapped_column(Numeric(8, 4))
    reason: Mapped[str | None] = mapped_column(Text)
    adjudicated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


class PointResolution(Base):
    """Persisted exact resolution for each point (means are stored unrounded)."""

    __tablename__ = "point_resolutions"
    __table_args__ = (
        UniqueConstraint("script_id", "point_key", name="uq_resolution_point"),
        {"schema": "review"},
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    script_id: Mapped[int] = mapped_column(ForeignKey("review.scripts.id"), nullable=False)
    point_key: Mapped[str] = mapped_column(String(20), nullable=False)
    status: Mapped[str] = mapped_column(String(30), nullable=False, default="INCOMPLETE")
    source: Mapped[str | None] = mapped_column(String(20))
    mean_exact: Mapped[Decimal | None] = mapped_column(Numeric(8, 4))
    effective_score: Mapped[Decimal | None] = mapped_column(Numeric(8, 4))
    submission_a_id: Mapped[int | None] = mapped_column(ForeignKey("review.submissions.id"))
    submission_b_id: Mapped[int | None] = mapped_column(ForeignKey("review.submissions.id"))
    dispute_id: Mapped[int | None] = mapped_column(ForeignKey("review.disputes.id"))
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


class PublicationPreview(Base):
    __tablename__ = "publication_previews"
    __table_args__ = (
        UniqueConstraint("script_id", "snapshot_hash", name="uq_preview_hash"),
        {"schema": "review"},
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    script_id: Mapped[int] = mapped_column(ForeignKey("review.scripts.id"), nullable=False)
    snapshot_hash: Mapped[str] = mapped_column(String(80), nullable=False)
    payload: Mapped[dict] = mapped_column(JSONB, nullable=False)
    created_by: Mapped[int] = mapped_column(ForeignKey("identity.users.id"), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class Publication(Base):
    __tablename__ = "publications"
    __table_args__ = (
        Index(
            "uq_publication_approved_script",
            "script_id",
            unique=True,
            postgresql_where=text("status = 'APPROVED'"),
        ),
        {"schema": "review"},
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    script_id: Mapped[int] = mapped_column(ForeignKey("review.scripts.id"), nullable=False)
    exact_total: Mapped[Decimal] = mapped_column(Numeric(12, 4), nullable=False)
    published_score: Mapped[int] = mapped_column(Integer, nullable=False)
    breakdown: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    explanation: Mapped[str] = mapped_column(Text, nullable=False)
    snapshot_hash: Mapped[str] = mapped_column(String(80), nullable=False)
    snapshot: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    approved_by: Mapped[int] = mapped_column(ForeignKey("identity.users.id"), nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="APPROVED")
    invalidated_reason: Mapped[str | None] = mapped_column(String(300))
    invalidated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    approved_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class AuditLog(Base):
    __tablename__ = "audit_logs"
    __table_args__ = {"schema": "review"}

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    actor_user_id: Mapped[int | None] = mapped_column(ForeignKey("identity.users.id"))
    action: Mapped[str] = mapped_column(String(80), nullable=False)
    entity_type: Mapped[str] = mapped_column(String(60), nullable=False)
    entity_id: Mapped[int | None] = mapped_column(Integer)
    detail: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


# ---------------------------------------------------------------------------
# recheck schema — 成绩复核 / 受控查卷
#
# 设计要点：
# * 源材料页（source_pages）保留完整原件（含阅卷人编号、内部意见、隐藏标记、
#   混入他人页），永远不直接送往浏览器；考生只能拿到脱敏后的派生件。
# * 派生件按“申请允许页集 + 遮蔽规则版本 + 源版本”生成，规则/源更新后旧件
#   立即 STALE，授权撤回则 REVOKED，两者都拒绝新请求；已完成的交付记录保留。
# * 在线会话逐页取页，每次返回前重新核对当前授权、会话状态与派生件状态。
# ---------------------------------------------------------------------------
class RecheckSourcePage(Base):
    """答卷材料夹中的源页面（含无权内容与隐藏标记的模拟原件）。"""

    __tablename__ = "source_pages"
    __table_args__ = (
        UniqueConstraint("script_id", "page_no", name="uq_source_page_no"),
        {"schema": "recheck"},
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    script_id: Mapped[int] = mapped_column(ForeignKey("review.scripts.id"), nullable=False)
    page_no: Mapped[int] = mapped_column(Integer, nullable=False)
    owner_kind: Mapped[str] = mapped_column(String(10), nullable=False)  # OWN / MIXED
    origin_script_code: Mapped[str] = mapped_column(String(60), nullable=False)
    # 三个层次各自携带模拟的无权内容与隐藏标记，脱敏时逐层清除
    text_layer: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    thumbnail: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    attachment_meta: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    source_version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class RecheckApplication(Base):
    __tablename__ = "recheck_applications"
    __table_args__ = (
        Index(
            "uq_recheck_app_active_script",
            "script_id",
            unique=True,
            postgresql_where=text("status IN ('DRAFT', 'SUBMITTED', 'APPROVED')"),
        ),
        {"schema": "recheck"},
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    candidate_user_id: Mapped[int] = mapped_column(ForeignKey("identity.users.id"), nullable=False)
    script_id: Mapped[int] = mapped_column(ForeignKey("review.scripts.id"), nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="DRAFT")
    reason: Mapped[str] = mapped_column(Text, nullable=False, default="")
    # 批准时冻结的允许页集；之后任何入口都只能取这些页
    approved_page_nos: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    rule_version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    approved_by: Mapped[int | None] = mapped_column(ForeignKey("identity.users.id"))
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    reject_reason: Mapped[str | None] = mapped_column(String(500))
    withdrawn_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    withdraw_reason: Mapped[str | None] = mapped_column(String(500))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


class RecheckIssue(Base):
    """逐项争点：漏评 / 加总错误 / 材料归属，issue_key 防重复申请。"""

    __tablename__ = "recheck_issues"
    __table_args__ = (
        UniqueConstraint("application_id", "issue_key", name="uq_recheck_issue_key"),
        {"schema": "recheck"},
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    application_id: Mapped[int] = mapped_column(ForeignKey("recheck.recheck_applications.id"), nullable=False)
    issue_type: Mapped[str] = mapped_column(String(30), nullable=False)
    issue_key: Mapped[str] = mapped_column(String(120), nullable=False)
    page_no: Mapped[int | None] = mapped_column(Integer)
    point_key: Mapped[str | None] = mapped_column(String(20))
    detail: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="RAISED")
    raised_by: Mapped[int] = mapped_column(ForeignKey("identity.users.id"), nullable=False)
    raised_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    # 补充异议/补交证据追加在同一争点上，不新开重复争点
    supplements: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    reviewer_user_id: Mapped[int | None] = mapped_column(ForeignKey("identity.users.id"))
    review_note: Mapped[str | None] = mapped_column(Text)
    evidence_required: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    evidence_note: Mapped[str | None] = mapped_column(String(500))
    boundary_note: Mapped[str | None] = mapped_column(Text)
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    reply_id: Mapped[int | None] = mapped_column(ForeignKey("recheck.recheck_replies.id"))


class RecheckMaterialPage(Base):
    """申请维度的材料准备台账：本人页待脱敏，混入页直接隔离核查。"""

    __tablename__ = "recheck_material_pages"
    __table_args__ = (
        UniqueConstraint("application_id", "page_no", name="uq_recheck_material_page"),
        {"schema": "recheck"},
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    application_id: Mapped[int] = mapped_column(ForeignKey("recheck.recheck_applications.id"), nullable=False)
    source_page_id: Mapped[int] = mapped_column(ForeignKey("recheck.source_pages.id"), nullable=False)
    page_no: Mapped[int] = mapped_column(Integer, nullable=False)
    owner_kind: Mapped[str] = mapped_column(String(10), nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="PENDING")
    quarantine_reason: Mapped[str | None] = mapped_column(String(500))
    prepared_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class SanitizedDerivative(Base):
    """脱敏派生件：静态下载与在线会话共用同一份按需生成产物。"""

    __tablename__ = "sanitized_derivatives"
    __table_args__ = (
        Index(
            "uq_derivative_active_page",
            "application_id",
            "page_no",
            unique=True,
            postgresql_where=text("status = 'ACTIVE'"),
        ),
        {"schema": "recheck"},
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    application_id: Mapped[int] = mapped_column(ForeignKey("recheck.recheck_applications.id"), nullable=False)
    material_page_id: Mapped[int] = mapped_column(ForeignKey("recheck.recheck_material_pages.id"), nullable=False)
    page_no: Mapped[int] = mapped_column(Integer, nullable=False)
    rule_version: Mapped[int] = mapped_column(Integer, nullable=False)
    source_version: Mapped[int] = mapped_column(Integer, nullable=False)
    content_hash: Mapped[str] = mapped_column(String(80), nullable=False)
    payload: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    removed_markers: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    generation_cost: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="ACTIVE")
    generated_by: Mapped[int | None] = mapped_column(ForeignKey("identity.users.id"))
    generated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    stale_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class RecheckDelivery(Base):
    """已交付记录：下载/在线取页都留痕，撤回不抹除已交付事实。"""

    __tablename__ = "recheck_deliveries"
    __table_args__ = ({"schema": "recheck"},)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    application_id: Mapped[int] = mapped_column(ForeignKey("recheck.recheck_applications.id"), nullable=False)
    channel: Mapped[str] = mapped_column(String(20), nullable=False)
    page_no: Mapped[int] = mapped_column(Integer, nullable=False)
    derivative_id: Mapped[int | None] = mapped_column(ForeignKey("recheck.sanitized_derivatives.id"))
    session_id: Mapped[int | None] = mapped_column(ForeignKey("recheck.recheck_sessions.id"))
    actor_user_id: Mapped[int] = mapped_column(ForeignKey("identity.users.id"), nullable=False)
    content_hash: Mapped[str | None] = mapped_column(String(80))
    rule_version: Mapped[int | None] = mapped_column(Integer)
    source_version: Mapped[int | None] = mapped_column(Integer)
    detail: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class RecheckProxyGrant(Base):
    """代理人授权：到期或撤销后不得再取材料。"""

    __tablename__ = "recheck_proxy_grants"
    __table_args__ = (
        Index(
            "uq_proxy_active_app",
            "application_id",
            unique=True,
            postgresql_where=text("revoked_at IS NULL"),
        ),
        {"schema": "recheck"},
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    application_id: Mapped[int] = mapped_column(ForeignKey("recheck.recheck_applications.id"), nullable=False)
    agent_user_id: Mapped[int] = mapped_column(ForeignKey("identity.users.id"), nullable=False)
    granted_by: Mapped[int] = mapped_column(ForeignKey("identity.users.id"), nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    revoke_reason: Mapped[str | None] = mapped_column(String(300))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class RecheckSession(Base):
    """受控在线查卷会话：预约、身份复验、断线恢复与到期关闭。"""

    __tablename__ = "recheck_sessions"
    __table_args__ = (
        Index(
            "uq_recheck_session_open",
            "application_id",
            unique=True,
            postgresql_where=text("status IN ('SCHEDULED', 'ACTIVE')"),
        ),
        {"schema": "recheck"},
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    application_id: Mapped[int] = mapped_column(ForeignKey("recheck.recheck_applications.id"), nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="SCHEDULED")
    scheduled_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    resume_token: Mapped[str | None] = mapped_column(String(80))
    identity_reverified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_activity_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    close_reason: Mapped[str | None] = mapped_column(String(300))
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_by: Mapped[int] = mapped_column(ForeignKey("identity.users.id"), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class RecheckSessionView(Base):
    """会话内逐页查看/逐项指出问题的轨迹；终态会话不可再写入。"""

    __tablename__ = "recheck_session_views"
    __table_args__ = ({"schema": "recheck"},)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    session_id: Mapped[int] = mapped_column(ForeignKey("recheck.recheck_sessions.id"), nullable=False)
    application_id: Mapped[int] = mapped_column(ForeignKey("recheck.recheck_applications.id"), nullable=False)
    page_no: Mapped[int] = mapped_column(Integer, nullable=False)
    action: Mapped[str] = mapped_column(String(20), nullable=False)
    issue_id: Mapped[int | None] = mapped_column(ForeignKey("recheck.recheck_issues.id"))
    actor_user_id: Mapped[int] = mapped_column(ForeignKey("identity.users.id"), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class RecheckReply(Base):
    """正式答复版本：发出后不可改，只可追加新版本。"""

    __tablename__ = "recheck_replies"
    __table_args__ = (
        UniqueConstraint("application_id", "version_no", name="uq_recheck_reply_version"),
        {"schema": "recheck"},
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    application_id: Mapped[int] = mapped_column(ForeignKey("recheck.recheck_applications.id"), nullable=False)
    version_no: Mapped[int] = mapped_column(Integer, nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="DRAFT")
    body: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    issued_by: Mapped[int | None] = mapped_column(ForeignKey("identity.users.id"))
    issued_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class RecheckErratum(Base):
    """静态材料发布后确认差错：增加勘误并通知已取件者，旧副本不消失。"""

    __tablename__ = "recheck_errata"
    __table_args__ = ({"schema": "recheck"},)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    application_id: Mapped[int] = mapped_column(ForeignKey("recheck.recheck_applications.id"), nullable=False)
    page_no: Mapped[int] = mapped_column(Integer, nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    old_source_version: Mapped[int] = mapped_column(Integer, nullable=False)
    new_source_version: Mapped[int] = mapped_column(Integer, nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="PENDING")
    notified_delivery_ids: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    created_by: Mapped[int] = mapped_column(ForeignKey("identity.users.id"), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    notified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class ScoreCorrection(Base):
    """成绩更正：复核员只能发起，批准后才生效；模拟件禁止进入正式成绩。"""

    __tablename__ = "score_corrections"
    __table_args__ = ({"schema": "recheck"},)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    application_id: Mapped[int] = mapped_column(ForeignKey("recheck.recheck_applications.id"), nullable=False)
    issue_id: Mapped[int] = mapped_column(ForeignKey("recheck.recheck_issues.id"), nullable=False)
    point_key: Mapped[str | None] = mapped_column(String(20))
    old_score: Mapped[str | None] = mapped_column(String(60))
    new_score: Mapped[str | None] = mapped_column(String(60))
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    is_simulation: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="PENDING")
    requested_by: Mapped[int] = mapped_column(ForeignKey("identity.users.id"), nullable=False)
    approved_by: Mapped[int | None] = mapped_column(ForeignKey("identity.users.id"))
    approval_note: Mapped[str | None] = mapped_column(String(500))
    new_publication_id: Mapped[int | None] = mapped_column(ForeignKey("review.publications.id"))
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
