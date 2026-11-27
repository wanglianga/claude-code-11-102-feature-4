"""成绩复核 / 受控查卷工作流。

流程边界（对应业务约束）：

* 考生只能对**本人已发布**成绩提出复核，逐项选择漏评/加总错误/材料归属，
  同一争点（issue_key）不得重复申请；
* 查卷批准岗冻结“允许页集”，混入他人页不进页集并转归属异常核查；
* 复核员只按适用规则核对原评分与作答，主观分歧说明受理边界，**不直接手改成绩**，
  确有差错只能发起成绩更正，经批准后才生效，模拟件永远不能进入正式成绩；
* 静态下载与在线会话共用按需脱敏引擎（见 :mod:`recheck_materials`）；
* 撤回只关闭未进行的预约与后续核查、停止新下载，已交付记录与已生效更正保留。
"""

from __future__ import annotations

from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..constants import (
    APPLICATION_ANSWERED,
    APPLICATION_APPROVED,
    APPLICATION_DRAFT,
    APPLICATION_REJECTED,
    APPLICATION_SUBMITTED,
    APPLICATION_WITHDRAWN,
    CORRECTION_APPROVED,
    CORRECTION_PENDING,
    CORRECTION_REJECTED,
    DELIVERY_STATIC,
    ERRATUM_NOTIFIED,
    ERRATUM_PENDING,
    ISSUE_EVIDENCE_PENDING,
    ISSUE_MATERIAL_OWNERSHIP,
    ISSUE_RAISED,
    ISSUE_REJECTED,
    ISSUE_SUPERSEDED,
    ISSUE_UNDER_REVIEW,
    ISSUE_UPHELD,
    PAGE_MIXED,
    PAGE_OWN,
    PAGE_QUARANTINED,
    PUBLICATION_APPROVED,
    PUBLICATION_INVALIDATED,
    REPLY_ISSUED,
    ROLE_RECHECK_OFFICER,
    ROLE_RECHECKER,
    SESSION_CANCELLED,
    SESSION_SCHEDULED,
    SUBJECTIVE_BOUNDARY_NOTE,
)
from ..errors import bad_request, conflict, forbidden, not_found, precondition
from ..models import (
    CandidateIdentityMap,
    Publication,
    RecheckApplication,
    RecheckDelivery,
    RecheckErratum,
    RecheckIssue,
    RecheckMaterialPage,
    RecheckProxyGrant,
    RecheckSession,
    RecheckSourcePage,
    RecheckReply,
    ScoreCorrection,
    Script,
    User,
)
from ..scoring import exact_total, round_half_up_nonnegative, to_decimal
from .common import audit, now_utc
from . import recheck_materials as materials
from .resolution import current_publication, publication_payload, snapshot_hash

ACTIVE_APPLICATION_STATUSES = (APPLICATION_DRAFT, APPLICATION_SUBMITTED, APPLICATION_APPROVED)
STAFF_ROLES = (ROLE_RECHECK_OFFICER, ROLE_RECHECKER)


# ---------------------------------------------------------------------------
# 辅助查询
# ---------------------------------------------------------------------------
def _candidate_script_map(db: Session, user: User) -> dict[int, int]:
    rows = db.execute(
        select(CandidateIdentityMap).where(CandidateIdentityMap.candidate_user_id == user.id)
    ).scalars().all()
    return {row.script_id: row.candidate_user_id for row in rows}


def get_owned_application(db: Session, user: User, application_id: int) -> RecheckApplication:
    application = db.get(RecheckApplication, application_id)
    if application is None:
        raise not_found("复核申请不存在")
    if application.candidate_user_id != user.id:
        raise forbidden("只能访问本人的复核申请")
    return application


def _get_application_staff(db: Session, application_id: int) -> RecheckApplication:
    application = db.get(RecheckApplication, application_id)
    if application is None:
        raise not_found("复核申请不存在")
    return application


def _issues(db: Session, application_id: int) -> list[RecheckIssue]:
    return list(
        db.execute(
            select(RecheckIssue)
            .where(RecheckIssue.application_id == application_id)
            .order_by(RecheckIssue.id)
        ).scalars()
    )


def _proxy_for(db: Session, application: RecheckApplication, actor: User) -> RecheckProxyGrant | None:
    if actor.id == application.candidate_user_id:
        return None
    grant = db.execute(
        select(RecheckProxyGrant)
        .where(
            RecheckProxyGrant.application_id == application.id,
            RecheckProxyGrant.agent_user_id == actor.id,
            RecheckProxyGrant.revoked_at.is_(None),
        )
        .order_by(RecheckProxyGrant.id.desc())
    ).scalars().first()
    if grant is None:
        raise forbidden("当前账号不是该申请的考生本人或有效代理人")
    if grant.expires_at <= now_utc():
        raise forbidden("代理人授权已到期，不得继续取材料", "PROXY_EXPIRED")
    return grant


# ---------------------------------------------------------------------------
# 考生：申请 / 补充 / 撤回
# ---------------------------------------------------------------------------
def create_application(
    db: Session,
    *,
    actor: User,
    script_id: int,
    reason: str,
    issues: list[dict],
) -> RecheckApplication:
    owned = _candidate_script_map(db, actor)
    if script_id not in owned:
        raise not_found("答卷不存在或不属于当前考生")
    publication = current_publication(db, script_id)
    if publication is None or publication.status != PUBLICATION_APPROVED:
        raise precondition("成绩尚未正式公布，不能提出复核", "RESULT_NOT_PUBLISHED")

    existing = db.execute(
        select(RecheckApplication).where(
            RecheckApplication.script_id == script_id,
            RecheckApplication.status.in_(ACTIVE_APPLICATION_STATUSES),
        )
    ).scalar_one_or_none()
    if existing is not None:
        raise conflict("该答卷已有进行中的复核申请，请勿重复申请", "DUPLICATE_APPLICATION")

    keys = [item["issue_key"].strip() for item in issues]
    if len(set(keys)) != len(keys):
        raise conflict("同一申请内存在重复争点标签，两个标签不能指向同一争点", "DUPLICATE_ISSUE_KEY")

    application = RecheckApplication(
        candidate_user_id=actor.id,
        script_id=script_id,
        status=APPLICATION_SUBMITTED,
        reason=reason.strip(),
        rule_version=1,
    )
    db.add(application)
    db.flush()
    for item in issues:
        db.add(
            RecheckIssue(
                application_id=application.id,
                issue_type=item["issue_type"],
                issue_key=item["issue_key"].strip(),
                page_no=item.get("page_no"),
                point_key=item.get("point_key"),
                detail=item["detail"].strip(),
                status=ISSUE_RAISED,
                raised_by=actor.id,
            )
        )
    audit(
        db,
        actor_user_id=actor.id,
        action="recheck_application_submitted",
        entity_type="recheck_application",
        entity_id=application.id,
        detail={"script_id": script_id, "issue_count": len(issues)},
    )
    db.commit()
    return application


def supplement_issue(
    db: Session,
    *,
    actor: User,
    application_id: int,
    issue_key: str,
    content: str,
    evidence_ref: str | None,
) -> RecheckIssue:
    application = get_owned_application(db, actor, application_id)
    if application.status == APPLICATION_WITHDRAWN:
        raise conflict("申请已撤回，不能再补充异议", "APPLICATION_WITHDRAWN")
    issue = db.execute(
        select(RecheckIssue).where(
            RecheckIssue.application_id == application.id,
            RecheckIssue.issue_key == issue_key.strip(),
        )
    ).scalar_one_or_none()
    if issue is None:
        raise not_found("争点不存在；新争点应另行提出申请，不能借补充异议开新争点")
    entry = {
        "at": now_utc().isoformat(),
        "by_user_id": actor.id,
        "content": content.strip(),
        "evidence_ref": evidence_ref,
    }
    issue.supplements = list(issue.supplements or []) + [entry]
    # 补交证据后，待补证争点回到核查中；已结论争点保留结论，等待下一版答复。
    if issue.status == ISSUE_EVIDENCE_PENDING:
        issue.status = ISSUE_UNDER_REVIEW
        issue.evidence_required = False
    audit(
        db,
        actor_user_id=actor.id,
        action="recheck_issue_supplemented",
        entity_type="recheck_issue",
        entity_id=issue.id,
        detail={"issue_key": issue.issue_key, "has_evidence": bool(evidence_ref)},
    )
    db.commit()
    return issue


def withdraw_application(db: Session, *, actor: User, application_id: int, reason: str) -> RecheckApplication:
    application = get_owned_application(db, actor, application_id)
    if application.status not in (APPLICATION_SUBMITTED, APPLICATION_APPROVED):
        raise conflict("当前状态下不能撤回：仅待批准或已批准查卷的申请可撤回", "WITHDRAW_NOT_ALLOWED")
    application.status = APPLICATION_WITHDRAWN
    application.withdraw_reason = reason.strip()
    application.withdrawn_at = now_utc()

    # 只关闭未进行的预约；进行中/已结束会话保留轨迹。
    scheduled = db.execute(
        select(RecheckSession).where(
            RecheckSession.application_id == application.id,
            RecheckSession.status == SESSION_SCHEDULED,
        )
    ).scalars().all()
    for session in scheduled:
        session.status = SESSION_CANCELLED
        session.close_reason = "申请撤回，未进行的预约自动取消"
        session.closed_at = now_utc()

    revoked = materials.revoke_all_derivatives(db, application.id)
    audit(
        db,
        actor_user_id=actor.id,
        action="recheck_application_withdrawn",
        entity_type="recheck_application",
        entity_id=application.id,
        detail={"reason": reason, "revoked_derivatives": revoked},
    )
    db.commit()
    return application


# ---------------------------------------------------------------------------
# 工作人员：批准 / 驳回 / 材料台账 / 归属异常
# ---------------------------------------------------------------------------
def _require_officer(actor: User) -> None:
    if actor.role != ROLE_RECHECK_OFFICER:
        raise forbidden("只有查卷批准岗可以办理批准与材料管控")


def _require_rechecker(actor: User) -> None:
    if actor.role != ROLE_RECHECKER:
        raise forbidden("只有复核员可以核对争点并出具答复")


def staff_list(db: Session, actor: User) -> list[dict]:
    if actor.role not in STAFF_ROLES:
        raise forbidden("工作人员才可访问复核工作台")
    from . import recheck_serializers as serializers

    applications = db.execute(
        select(RecheckApplication).order_by(RecheckApplication.id)
    ).scalars().all()
    return [serializers.application_dict(db, app, include_material=True) for app in applications]


def approve_application(db: Session, *, actor: User, application_id: int) -> RecheckApplication:
    _require_officer(actor)
    application = _get_application_staff(db, application_id)
    if application.status != APPLICATION_SUBMITTED:
        raise conflict("只有待批准申请可以批准", "APPROVE_NOT_ALLOWED")
    source_pages = db.execute(
        select(RecheckSourcePage)
        .where(RecheckSourcePage.script_id == application.script_id)
        .order_by(RecheckSourcePage.page_no)
    ).scalars().all()
    if not source_pages:
        raise precondition("源材料页尚未建档，无法批准查卷", "SOURCE_PAGES_MISSING")

    approved_pages: list[int] = []
    for source in source_pages:
        existing = db.execute(
            select(RecheckMaterialPage).where(
                RecheckMaterialPage.application_id == application.id,
                RecheckMaterialPage.page_no == source.page_no,
            )
        ).scalar_one_or_none()
        if existing is not None:
            continue
        if source.owner_kind == PAGE_MIXED:
            # 混入页永不进入批准页集，直接隔离为归属异常。
            page = RecheckMaterialPage(
                application_id=application.id,
                source_page_id=source.id,
                page_no=source.page_no,
                owner_kind=PAGE_MIXED,
                status=PAGE_QUARANTINED,
                quarantine_reason=f"材料归属异常：该页实际属于 {source.origin_script_code}，转核查",
            )
        else:
            page = RecheckMaterialPage(
                application_id=application.id,
                source_page_id=source.id,
                page_no=source.page_no,
                owner_kind=PAGE_OWN,
                status="PENDING",
            )
            approved_pages.append(source.page_no)
        db.add(page)
    application.status = APPLICATION_APPROVED
    application.approved_by = actor.id
    application.approved_at = now_utc()
    application.approved_page_nos = approved_pages
    audit(
        db,
        actor_user_id=actor.id,
        action="recheck_application_approved",
        entity_type="recheck_application",
        entity_id=application.id,
        detail={"approved_page_nos": approved_pages},
    )
    db.commit()
    return application


def reject_application(db: Session, *, actor: User, application_id: int, reason: str) -> RecheckApplication:
    _require_officer(actor)
    application = _get_application_staff(db, application_id)
    if application.status != APPLICATION_SUBMITTED:
        raise conflict("只有待批准申请可以驳回", "REJECT_NOT_ALLOWED")
    application.status = APPLICATION_REJECTED
    application.reject_reason = reason.strip()
    audit(
        db,
        actor_user_id=actor.id,
        action="recheck_application_rejected",
        entity_type="recheck_application",
        entity_id=application.id,
        detail={"reason": reason},
    )
    db.commit()
    return application


def bump_rule_version(db: Session, *, actor: User, application_id: int, reason: str) -> RecheckApplication:
    """遮蔽/受理规则更新：升规则版本，旧派生件停止新下载，合法已交付记录保留。"""
    _require_officer(actor)
    application = _get_application_staff(db, application_id)
    if application.status == APPLICATION_WITHDRAWN:
        raise conflict("申请已撤回，无需更新规则", "APPLICATION_WITHDRAWN")
    application.rule_version = int(application.rule_version or 1) + 1
    # 现有 ACTIVE 派生件在下次取件时由 _expire_stale_derivatives 判定过期；
    # 这里立即落 STALE，使工作台与审计即时可见。
    stale = materials.mark_derivatives_stale_for_rule(db, application.id, application.rule_version)
    audit(
        db,
        actor_user_id=actor.id,
        action="recheck_rule_version_bumped",
        entity_type="recheck_application",
        entity_id=application.id,
        detail={"new_rule_version": application.rule_version, "reason": reason, "stale_derivatives": stale},
    )
    db.commit()
    return application


def resolve_ownership_anomaly(
    db: Session, *, actor: User, material_page_id: int, result_note: str
) -> RecheckMaterialPage:
    _require_officer(actor)
    page = db.get(RecheckMaterialPage, material_page_id)
    if page is None:
        raise not_found("材料页不存在")
    if page.owner_kind != PAGE_MIXED:
        raise conflict("只有混入他人页需要办理归属异常核查")
    page.quarantine_reason = f"{page.quarantine_reason or ''}｜核查结论：{result_note.strip()}".strip("｜")
    audit(
        db,
        actor_user_id=actor.id,
        action="recheck_ownership_anomaly_resolved",
        entity_type="recheck_material_page",
        entity_id=page.id,
        detail={"result_note": result_note},
    )
    db.commit()
    return page


# ---------------------------------------------------------------------------
# 复核员：争点核对 / 成绩更正 / 正式答复
# ---------------------------------------------------------------------------
def review_issue(
    db: Session,
    *,
    actor: User,
    application_id: int,
    issue_id: int,
    action: str,
    note: str,
    boundary_note: str | None,
    evidence_note: str | None,
) -> RecheckIssue:
    _require_rechecker(actor)
    application = _get_application_staff(db, application_id)
    if application.status not in (APPLICATION_APPROVED, APPLICATION_ANSWERED):
        raise conflict("申请尚未批准查卷，不能核对争点", "ISSUE_REVIEW_NOT_OPEN")
    issue = db.get(RecheckIssue, issue_id)
    if issue is None or issue.application_id != application.id:
        raise not_found("争点不存在或不属于该申请")
    issue.reviewer_user_id = actor.id
    issue.review_note = note.strip()
    issue.reviewed_at = now_utc()
    if action == "UPHELD":
        issue.status = ISSUE_UPHELD
        issue.boundary_note = None
    elif action == "REJECTED":
        issue.status = ISSUE_REJECTED
        # 主观分歧必须写明受理边界，不能变成重新自由给分
        issue.boundary_note = (boundary_note or "").strip() or SUBJECTIVE_BOUNDARY_NOTE
    elif action == "EVIDENCE_PENDING":
        issue.status = ISSUE_EVIDENCE_PENDING
        issue.evidence_required = True
        issue.evidence_note = (evidence_note or "").strip() or "请补充可支撑该争点的材料说明"
    else:
        issue.status = ISSUE_UNDER_REVIEW
    audit(
        db,
        actor_user_id=actor.id,
        action=f"recheck_issue_{action.lower()}",
        entity_type="recheck_issue",
        entity_id=issue.id,
        detail={"issue_type": issue.issue_type},
    )
    db.commit()
    return issue


def request_correction(
    db: Session,
    *,
    actor: User,
    application_id: int,
    issue_id: int,
    new_score: Decimal | None,
    reason: str,
    is_simulation: bool,
) -> ScoreCorrection:
    _require_rechecker(actor)
    application = _get_application_staff(db, application_id)
    issue = db.get(RecheckIssue, issue_id)
    if issue is None or issue.application_id != application.id:
        raise not_found("争点不存在或不属于该申请")
    if issue.status != ISSUE_UPHELD:
        raise conflict("只有异议成立的争点才能发起成绩更正", "CORRECTION_REQUIRES_UPHELD")
    if issue.issue_type == ISSUE_MATERIAL_OWNERSHIP:
        raise bad_request("材料归属问题不产生分数更正，归属结论在正式答复中说明")
    existing = db.execute(
        select(ScoreCorrection).where(
            ScoreCorrection.issue_id == issue.id,
            ScoreCorrection.status == CORRECTION_PENDING,
        )
    ).scalar_one_or_none()
    if existing is not None:
        raise conflict("该争点已有待批准的成绩更正", "CORRECTION_DUPLICATE")

    publication = current_publication(db, application.script_id)
    old_score = None
    if publication and publication.breakdown:
        for point in publication.breakdown.get("points", []):
            if point.get("point_key") == issue.point_key:
                old_score = point.get("effective_score")
                break
    correction = ScoreCorrection(
        application_id=application.id,
        issue_id=issue.id,
        point_key=issue.point_key,
        old_score=str(old_score) if old_score is not None else None,
        new_score=str(new_score) if new_score is not None else None,
        reason=reason.strip(),
        is_simulation=is_simulation,
        status=CORRECTION_PENDING,
        requested_by=actor.id,
    )
    db.add(correction)
    db.flush()
    audit(
        db,
        actor_user_id=actor.id,
        action="score_correction_requested",
        entity_type="score_correction",
        entity_id=correction.id,
        detail={"simulation": is_simulation, "point_key": issue.point_key},
    )
    db.commit()
    return correction


def _apply_correction_to_publication(db: Session, application: RecheckApplication, correction: ScoreCorrection) -> Publication:
    script = db.get(Script, application.script_id)
    old = current_publication(db, script.id)
    payload = publication_payload(db, script)
    points = payload["points"]
    if correction.point_key:
        target = next((p for p in points if p["point_key"] == correction.point_key), None)
        if target is None:
            raise bad_request("更正指向的评分点不存在于当前细则")
        target["effective_score"] = f"{to_decimal(correction.new_score):.4f}"
        target["source"] = "RECHECK_CORRECTION"
    scores = [to_decimal(p["effective_score"]) for p in points if p["effective_score"]]
    total = exact_total(scores)
    payload["points"] = points
    payload["exact_total"] = f"{total:.4f}"
    payload["score_revision"] = int(script.score_revision or 0) + 1
    new_hash = snapshot_hash({k: v for k, v in payload.items() if k != "snapshot_hash"})

    if old is not None and old.status == PUBLICATION_APPROVED:
        old.status = PUBLICATION_INVALIDATED
        old.invalidated_at = now_utc()
        old.invalidated_reason = f"复核成绩更正（更正单 #{correction.id}）批准后被新版本取代"
    publication = Publication(
        script_id=script.id,
        exact_total=total,
        published_score=round_half_up_nonnegative(total),
        breakdown={
            "score_revision": payload["score_revision"],
            "points": points,
            "exact_total": payload["exact_total"],
            "correction_id": correction.id,
        },
        explanation=f"依据复核成绩更正（更正单 #{correction.id}）重新发布：{correction.reason}",
        snapshot_hash=new_hash,
        snapshot={k: v for k, v in payload.items() if k != "snapshot_hash"},
        approved_by=correction.approved_by,
        status=PUBLICATION_APPROVED,
    )
    db.add(publication)
    db.flush()
    script.score_revision = payload["score_revision"]
    script.status = "PUBLISHED"
    return publication


def decide_correction(
    db: Session, *, actor: User, correction_id: int, approve: bool, note: str
) -> ScoreCorrection:
    _require_officer(actor)
    correction = db.get(ScoreCorrection, correction_id)
    if correction is None:
        raise not_found("成绩更正单不存在")
    if correction.status != CORRECTION_PENDING:
        raise conflict("该更正单已办结", "CORRECTION_ALREADY_DECIDED")
    correction.approval_note = note.strip()
    if not approve:
        correction.status = CORRECTION_REJECTED
    else:
        if correction.is_simulation:
            # 硬性红线：模拟复核不得进入正式成绩
            raise conflict("模拟复核更正不得批准进入正式成绩", "SIMULATION_NOT_APPROVABLE")
        application = db.get(RecheckApplication, correction.application_id)
        correction.approved_by = actor.id
        correction.approved_at = now_utc()
        publication = _apply_correction_to_publication(db, application, correction)
        correction.new_publication_id = publication.id
        correction.status = CORRECTION_APPROVED
        issue = db.get(RecheckIssue, correction.issue_id)
        if issue is not None:
            issue.status = ISSUE_SUPERSEDED
    audit(
        db,
        actor_user_id=actor.id,
        action=f"score_correction_{'approved' if approve else 'rejected'}",
        entity_type="score_correction",
        entity_id=correction.id,
        detail={"note": note},
    )
    db.commit()
    return correction


def issue_reply(
    db: Session, *, actor: User, application_id: int, summary: str, issue_items: list[dict]
) -> RecheckReply:
    _require_rechecker(actor)
    application = _get_application_staff(db, application_id)
    if application.status not in (APPLICATION_APPROVED, APPLICATION_ANSWERED):
        raise conflict("申请未批准查卷，不能出具正式答复")
    issues = _issues(db, application.id)
    by_id = {issue.id: issue for issue in issues}
    if {item["issue_id"] for item in issue_items} != set(by_id):
        raise bad_request("正式答复必须逐项覆盖该申请的全部争点")
    unconcluded = [i for i in issues if i.status not in (ISSUE_UPHELD, ISSUE_REJECTED, ISSUE_SUPERSEDED)]
    if unconcluded:
        raise conflict(
            "仍有争点未完成核查（含待补证），不能发出正式答复",
            "ISSUES_NOT_CONCLUDED",
            pending=[i.issue_key for i in unconcluded],
        )
    last_version = db.execute(
        select(RecheckReply)
        .where(RecheckReply.application_id == application.id)
        .order_by(RecheckReply.version_no.desc())
    ).scalars().first()
    version_no = (last_version.version_no + 1) if last_version else 1
    body = {
        "summary": summary.strip(),
        "boundary_note": SUBJECTIVE_BOUNDARY_NOTE,
        "items": [
            {
                "issue_id": item["issue_id"],
                "issue_key": by_id[item["issue_id"]].issue_key,
                "issue_type": by_id[item["issue_id"]].issue_type,
                "status": by_id[item["issue_id"]].status,
                "conclusion": item["conclusion"].strip(),
                "boundary_note": by_id[item["issue_id"]].boundary_note,
            }
            for item in issue_items
        ],
    }
    reply = RecheckReply(
        application_id=application.id,
        version_no=version_no,
        status=REPLY_ISSUED,
        body=body,
        issued_by=actor.id,
        issued_at=now_utc(),
    )
    db.add(reply)
    db.flush()
    for issue in issues:
        issue.reply_id = reply.id
    application.status = APPLICATION_ANSWERED
    audit(
        db,
        actor_user_id=actor.id,
        action="recheck_reply_issued",
        entity_type="recheck_reply",
        entity_id=reply.id,
        detail={"version_no": version_no},
    )
    db.commit()
    return reply


# ---------------------------------------------------------------------------
# 勘误：静态材料发布后确认差错
# ---------------------------------------------------------------------------
def create_erratum(
    db: Session, *, actor: User, application_id: int, page_no: int, description: str
) -> RecheckErratum:
    _require_officer(actor)
    application = _get_application_staff(db, application_id)
    page = db.execute(
        select(RecheckMaterialPage).where(
            RecheckMaterialPage.application_id == application.id,
            RecheckMaterialPage.page_no == page_no,
        )
    ).scalar_one_or_none()
    if page is None:
        raise not_found("材料页不存在")
    source = db.get(RecheckSourcePage, page.source_page_id)
    old_version = int(source.source_version)
    source.source_version = old_version + 1
    materials.mark_derivatives_stale_for_source(db, source.id)
    erratum = RecheckErratum(
        application_id=application.id,
        page_no=page_no,
        description=description.strip(),
        old_source_version=old_version,
        new_source_version=old_version + 1,
        status=ERRATUM_PENDING,
        created_by=actor.id,
    )
    db.add(erratum)
    db.flush()
    audit(
        db,
        actor_user_id=actor.id,
        action="recheck_erratum_created",
        entity_type="recheck_erratum",
        entity_id=erratum.id,
        detail={"page_no": page_no, "old_version": old_version, "new_version": old_version + 1},
    )
    db.commit()
    return erratum


def notify_erratum(db: Session, *, actor: User, erratum_id: int) -> RecheckErratum:
    _require_officer(actor)
    erratum = db.get(RecheckErratum, erratum_id)
    if erratum is None:
        raise not_found("勘误不存在")
    if erratum.status == ERRATUM_NOTIFIED:
        raise conflict("该勘误已完成通知", "ERRATUM_ALREADY_NOTIFIED")
    # 通知对象 = 在旧版本期间通过静态入口取走过该页的考生；已下载副本无法远程收回。
    deliveries = db.execute(
        select(RecheckDelivery).where(
            RecheckDelivery.application_id == erratum.application_id,
            RecheckDelivery.page_no == erratum.page_no,
            RecheckDelivery.channel == DELIVERY_STATIC,
            RecheckDelivery.source_version == erratum.old_source_version,
        )
    ).scalars().all()
    erratum.notified_delivery_ids = [d.id for d in deliveries]
    erratum.status = ERRATUM_NOTIFIED
    erratum.notified_at = now_utc()
    audit(
        db,
        actor_user_id=actor.id,
        action="recheck_erratum_notified",
        entity_type="recheck_erratum",
        entity_id=erratum.id,
        detail={"notified_deliveries": len(deliveries)},
    )
    db.commit()
    return erratum
