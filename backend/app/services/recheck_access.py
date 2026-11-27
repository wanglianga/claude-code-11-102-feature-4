"""查卷访问层：静态脱敏取件、受控在线会话、代理人授权与考生待办。

在线会话的约束：

* 预约后必须显式“身份复验”（凭预约时下发的 resume_token）才能进入 ACTIVE；
* 每次取页都重新核对申请授权、会话状态、到期时间与派生件状态，
  终态会话/旧会话不能继续索取后续页面；
* 断线恢复复用同一 resume_token，到期未活动则置 EXPIRED；
* 会话只返回本次批准页集内的脱敏图文，完整原件从不到达浏览器。
"""

from __future__ import annotations

import secrets
from datetime import timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..constants import (
    APPLICATION_ANSWERED,
    APPLICATION_APPROVED,
    APPLICATION_WITHDRAWN,
    DELIVERY_ONLINE_PAGE,
    DELIVERY_STATIC,
    ISSUE_EVIDENCE_PENDING,
    REPLY_ISSUED,
    SESSION_ACTIVE,
    SESSION_CANCELLED,
    SESSION_CLOSED,
    SESSION_EXPIRED,
    SESSION_FINISHED_STATUSES,
    SESSION_SCHEDULED,
    VIEW_MARKED_ISSUE,
    VIEW_OPENED,
)
from ..errors import bad_request, conflict, forbidden, not_found
from ..models import (
    RecheckApplication,
    RecheckDelivery,
    RecheckErratum,
    RecheckIssue,
    RecheckProxyGrant,
    RecheckReply,
    RecheckSession,
    RecheckSessionView,
    User,
)
from .common import audit, now_utc
from . import recheck_materials as materials
from . import recheck as workflow


# ---------------------------------------------------------------------------
# 代理人授权
# ---------------------------------------------------------------------------
def grant_proxy(
    db: Session, *, actor: User, application_id: int, agent_user_id: int, expires_at
) -> RecheckProxyGrant:
    workflow._require_officer(actor)
    application = workflow._get_application_staff(db, application_id)
    agent = db.get(User, agent_user_id)
    if agent is None:
        raise not_found("代理人账号不存在")
    if agent.id == application.candidate_user_id:
        raise bad_request("考生本人无需代理人授权")
    active = db.execute(
        select(RecheckProxyGrant).where(
            RecheckProxyGrant.application_id == application.id,
            RecheckProxyGrant.revoked_at.is_(None),
        )
    ).scalar_one_or_none()
    if active is not None:
        raise conflict("该申请已有有效代理人授权，请先撤销再改授", "PROXY_DUPLICATE")
    grant = RecheckProxyGrant(
        application_id=application.id,
        agent_user_id=agent.id,
        granted_by=actor.id,
        expires_at=expires_at,
    )
    db.add(grant)
    audit(
        db,
        actor_user_id=actor.id,
        action="recheck_proxy_granted",
        entity_type="recheck_proxy_grant",
        entity_id=None,
        detail={"application_id": application.id, "agent_user_id": agent.id},
    )
    db.commit()
    return grant


def revoke_proxy(db: Session, *, actor: User, grant_id: int, reason: str) -> RecheckProxyGrant:
    workflow._require_officer(actor)
    grant = db.get(RecheckProxyGrant, grant_id)
    if grant is None:
        raise not_found("代理人授权不存在")
    if grant.revoked_at is not None:
        raise conflict("该授权已撤销")
    grant.revoked_at = now_utc()
    grant.revoke_reason = reason
    audit(
        db,
        actor_user_id=actor.id,
        action="recheck_proxy_revoked",
        entity_type="recheck_proxy_grant",
        entity_id=grant.id,
        detail={"reason": reason},
    )
    db.commit()
    return grant


def _authorize_actor(db: Session, application: RecheckApplication, actor: User) -> str:
    """返回访问者身份：SELF 或 PROXY；到期/无效代理一律拒绝。"""
    if actor.id == application.candidate_user_id:
        return "SELF"
    workflow._proxy_for(db, application, actor)
    return "PROXY"


# ---------------------------------------------------------------------------
# 静态脱敏材料取件
# ---------------------------------------------------------------------------
def download_page(db: Session, *, actor: User, application_id: int, page_no: int) -> dict:
    application = db.get(RecheckApplication, application_id)
    if application is None:
        raise not_found("复核申请不存在")
    access_kind = _authorize_actor(db, application, actor)
    if application.status == APPLICATION_WITHDRAWN:
        raise conflict("申请已撤回，不能再下载材料", "APPLICATION_WITHDRAWN")
    if application.status not in (APPLICATION_APPROVED, APPLICATION_ANSWERED):
        raise conflict("申请尚未批准查卷，材料不可下载", "DOWNLOAD_NOT_OPEN")

    derivative = materials.get_or_generate_derivative(
        db, application=application, page_no=page_no, actor_user_id=actor.id
    )
    # 生成期间授权可能被撤回：返回前最后一道核验。
    materials.assert_return_allowed(db, application=application, derivative=derivative)
    delivery = materials.record_delivery(
        db,
        application=application,
        derivative=derivative,
        channel=DELIVERY_STATIC,
        actor_user_id=actor.id,
        detail={"access_kind": access_kind},
    )
    audit(
        db,
        actor_user_id=actor.id,
        action="recheck_static_delivered",
        entity_type="recheck_delivery",
        entity_id=delivery.id,
        detail={"page_no": page_no, "access_kind": access_kind},
    )
    db.commit()
    return {
        "delivery_id": delivery.id,
        "channel": DELIVERY_STATIC,
        "access_kind": access_kind,
        "material": derivative.payload,
        "redaction_summary": materials.redaction_summary(derivative.removed_markers),
        "notice": "静态材料为脱敏派生件，可离线阅读；若后续发布勘误，已下载副本无法远程收回，以勘误通知为准。",
    }


# ---------------------------------------------------------------------------
# 受控在线查卷会话
# ---------------------------------------------------------------------------
def schedule_session(
    db: Session, *, actor: User, application_id: int, scheduled_at, duration_minutes: int
) -> RecheckSession:
    application = workflow.get_owned_application(db, actor, application_id)
    if application.status not in (APPLICATION_APPROVED, APPLICATION_ANSWERED):
        raise conflict("只有已批准查卷的申请可以预约在线会话", "SESSION_NOT_ALLOWED")
    open_session = db.execute(
        select(RecheckSession).where(
            RecheckSession.application_id == application.id,
            RecheckSession.status.in_((SESSION_SCHEDULED, SESSION_ACTIVE)),
        )
    ).scalar_one_or_none()
    if open_session is not None:
        raise conflict("已有进行中或待开始的预约，请先结束或取消", "SESSION_OPEN_EXISTS")
    if scheduled_at.tzinfo is None:
        raise bad_request("预约时间需要带时区")
    session = RecheckSession(
        application_id=application.id,
        status=SESSION_SCHEDULED,
        scheduled_at=scheduled_at,
        expires_at=scheduled_at + timedelta(minutes=duration_minutes),
        resume_token=secrets.token_urlsafe(18),
        created_by=actor.id,
    )
    db.add(session)
    db.flush()
    audit(
        db,
        actor_user_id=actor.id,
        action="recheck_session_scheduled",
        entity_type="recheck_session",
        entity_id=session.id,
        detail={"duration_minutes": duration_minutes},
    )
    db.commit()
    return session


def _expire_if_needed(db: Session, session: RecheckSession) -> None:
    if session.status in (SESSION_ACTIVE, SESSION_SCHEDULED) and session.expires_at <= now_utc():
        session.status = SESSION_EXPIRED
        session.close_reason = "超过会话有效期自动关闭"
        session.closed_at = now_utc()
        db.commit()


def start_session(db: Session, *, actor: User, session_id: int, resume_token: str) -> RecheckSession:
    session = db.get(RecheckSession, session_id)
    if session is None:
        raise not_found("在线会话不存在")
    application = workflow.get_owned_application(db, actor, session.application_id)
    _expire_if_needed(db, session)
    if session.status == SESSION_EXPIRED:
        raise conflict("会话已过期，请重新预约", "SESSION_EXPIRED")
    if session.status in SESSION_FINISHED_STATUSES:
        raise conflict("该会话已结束，旧会话不能继续索取页面", "SESSION_FINISHED")
    if not secrets.compare_digest(resume_token or "", session.resume_token or ""):
        raise forbidden("身份复验令牌无效，拒绝进入会话", "RESUME_TOKEN_INVALID")
    if application.status == APPLICATION_WITHDRAWN:
        session.status = SESSION_CANCELLED
        session.close_reason = "申请撤回，预约取消"
        session.closed_at = now_utc()
        db.commit()
        raise conflict("申请已撤回，会话已取消", "APPLICATION_WITHDRAWN")
    session.status = SESSION_ACTIVE
    session.identity_reverified_at = now_utc()
    session.last_activity_at = now_utc()
    audit(
        db,
        actor_user_id=actor.id,
        action="recheck_session_started",
        entity_type="recheck_session",
        entity_id=session.id,
        detail={},
    )
    db.commit()
    return session


def _active_session(db: Session, actor: User, session_id: int) -> tuple[RecheckSession, RecheckApplication]:
    session = db.get(RecheckSession, session_id)
    if session is None:
        raise not_found("在线会话不存在")
    application = workflow.get_owned_application(db, actor, session.application_id)
    _expire_if_needed(db, session)
    if session.status == SESSION_EXPIRED:
        raise conflict("会话已过期，请重新预约", "SESSION_EXPIRED")
    if session.status in SESSION_FINISHED_STATUSES:
        raise conflict("会话已结束，不能再用旧会话索取后续页面", "SESSION_FINISHED")
    if session.status != SESSION_ACTIVE:
        raise conflict("请先通过身份复验进入会话", "SESSION_NOT_ACTIVE")
    if application.status == APPLICATION_WITHDRAWN:
        raise conflict("申请已撤回，会话取页已停止", "APPLICATION_WITHDRAWN")
    return session, application


def open_session_page(db: Session, *, actor: User, session_id: int, page_no: int) -> dict:
    session, application = _active_session(db, actor, session_id)
    derivative = materials.get_or_generate_derivative(
        db, application=application, page_no=page_no, actor_user_id=actor.id
    )
    materials.assert_return_allowed(db, application=application, derivative=derivative)
    view = RecheckSessionView(
        session_id=session.id,
        application_id=application.id,
        page_no=page_no,
        action=VIEW_OPENED,
        actor_user_id=actor.id,
    )
    db.add(view)
    delivery = materials.record_delivery(
        db,
        application=application,
        derivative=derivative,
        channel=DELIVERY_ONLINE_PAGE,
        actor_user_id=actor.id,
        session_id=session.id,
    )
    session.last_activity_at = now_utc()
    db.commit()
    return {
        "delivery_id": delivery.id,
        "view_id": view.id,
        "page_no": page_no,
        "material": derivative.payload,
        "redaction_summary": materials.redaction_summary(derivative.removed_markers),
        "approved_page_nos": list(application.approved_page_nos or []),
    }


def mark_session_issue(db: Session, *, actor: User, session_id: int, page_no: int, issue_id: int) -> RecheckSessionView:
    session, application = _active_session(db, actor, session_id)
    if page_no not in list(application.approved_page_nos or []):
        raise forbidden("只能在批准页集内逐项指出问题", "PAGE_NOT_APPROVED")
    issue = db.get(RecheckIssue, issue_id)
    if issue is None or issue.application_id != application.id:
        raise not_found("争点不存在或不属于该申请")
    view = RecheckSessionView(
        session_id=session.id,
        application_id=application.id,
        page_no=page_no,
        action=VIEW_MARKED_ISSUE,
        issue_id=issue.id,
        actor_user_id=actor.id,
    )
    db.add(view)
    session.last_activity_at = now_utc()
    audit(
        db,
        actor_user_id=actor.id,
        action="recheck_session_issue_marked",
        entity_type="recheck_session_view",
        entity_id=None,
        detail={"session_id": session.id, "issue_id": issue.id, "page_no": page_no},
    )
    db.commit()
    return view


def close_session(db: Session, *, actor: User, session_id: int) -> RecheckSession:
    session = db.get(RecheckSession, session_id)
    if session is None:
        raise not_found("在线会话不存在")
    workflow.get_owned_application(db, actor, session.application_id)
    if session.status in SESSION_FINISHED_STATUSES:
        return session
    session.status = SESSION_CLOSED
    session.closed_at = now_utc()
    session.close_reason = "考生主动结束会话"
    audit(
        db,
        actor_user_id=actor.id,
        action="recheck_session_closed",
        entity_type="recheck_session",
        entity_id=session.id,
        detail={},
    )
    db.commit()
    return session


# ---------------------------------------------------------------------------
# 考生待办：把争点状态、待补证、答复版本、勘误通知汇总成一份清单
# ---------------------------------------------------------------------------
def candidate_todo(db: Session, actor: User) -> dict:
    applications = db.execute(
        select(RecheckApplication)
        .where(RecheckApplication.candidate_user_id == actor.id)
        .order_by(RecheckApplication.id)
    ).scalars().all()
    items: list[dict] = []
    for application in applications:
        issues = list(
            db.execute(
                select(RecheckIssue).where(RecheckIssue.application_id == application.id)
            ).scalars()
        )
        pending_evidence = [i.issue_key for i in issues if i.status == ISSUE_EVIDENCE_PENDING]
        reply_rows = db.execute(
            select(RecheckReply)
            .where(RecheckReply.application_id == application.id, RecheckReply.status == REPLY_ISSUED)
            .order_by(RecheckReply.version_no)
        ).scalars().all()
        errata = db.execute(
            select(RecheckErratum).where(RecheckErratum.application_id == application.id)
        ).scalars().all()
        downloads = db.execute(
            select(RecheckDelivery).where(
                RecheckDelivery.application_id == application.id,
                RecheckDelivery.channel == DELIVERY_STATIC,
            )
        ).scalars().all()
        notified_errata = [
            {
                "erratum_id": e.id,
                "page_no": e.page_no,
                "description": e.description,
                "new_source_version": e.new_source_version,
                "notified_at": e.notified_at.isoformat() if e.notified_at else None,
            }
            for e in errata
            if any(d.id in (e.notified_delivery_ids or []) for d in downloads)
        ]
        items.append(
            {
                "application_id": application.id,
                "status": application.status,
                "pending_evidence_issues": pending_evidence,
                "latest_reply_version": reply_rows[-1].version_no if reply_rows else None,
                "erratum_notices": notified_errata,
                "downloaded_page_nos": sorted({d.page_no for d in downloads}),
                "todo": (
                    [f"争点 {key} 需补交证据" for key in pending_evidence]
                    + [f"第 {e['page_no']} 页材料有勘误，请阅读新版" for e in notified_errata]
                ),
            }
        )
    return {"applications": items}
