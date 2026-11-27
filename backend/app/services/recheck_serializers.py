"""复核域只读序列化：工作人员视图与考生本人视图统一在这里组装。"""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..constants import (
    APPLICATION_LABELS,
    CHANNEL_LABELS,
    CORRECTION_STATUS_LABELS,
    DERIVED_STATUS_LABELS,
    ERRATUM_STATUS_LABELS,
    ISSUE_STATUS_LABELS,
    ISSUE_TYPE_LABELS,
    PAGE_OWNERSHIP_LABELS,
    PAGE_STATUS_LABELS,
    SESSION_STATUS_LABELS,
)
from ..models import (
    RecheckApplication,
    RecheckDelivery,
    RecheckErratum,
    RecheckIssue,
    RecheckMaterialPage,
    RecheckProxyGrant,
    RecheckSession,
    RecheckSessionView,
    RecheckReply,
    SanitizedDerivative,
    ScoreCorrection,
    Script,
)
from . import recheck_materials as materials


def _dt(value) -> str | None:
    return value.isoformat() if value else None


def issue_dict(issue: RecheckIssue) -> dict:
    return {
        "issue_id": issue.id,
        "issue_type": issue.issue_type,
        "issue_type_label": ISSUE_TYPE_LABELS.get(issue.issue_type, issue.issue_type),
        "issue_key": issue.issue_key,
        "page_no": issue.page_no,
        "point_key": issue.point_key,
        "detail": issue.detail,
        "status": issue.status,
        "status_label": ISSUE_STATUS_LABELS.get(issue.status, issue.status),
        "supplements": list(issue.supplements or []),
        "evidence_required": issue.evidence_required,
        "evidence_note": issue.evidence_note,
        "review_note": issue.review_note,
        "boundary_note": issue.boundary_note,
        "reviewed_at": _dt(issue.reviewed_at),
        "raised_at": _dt(issue.raised_at),
        "reply_id": issue.reply_id,
    }


def material_page_dict(page: RecheckMaterialPage) -> dict:
    return {
        "material_page_id": page.id,
        "page_no": page.page_no,
        "owner_kind": page.owner_kind,
        "owner_label": PAGE_OWNERSHIP_LABELS.get(page.owner_kind, page.owner_kind),
        "status": page.status,
        "status_label": PAGE_STATUS_LABELS.get(page.status, page.status),
        "quarantine_reason": page.quarantine_reason,
        "prepared_at": _dt(page.prepared_at),
    }


def derivative_dict(derivative: SanitizedDerivative) -> dict:
    return {
        "derivative_id": derivative.id,
        "page_no": derivative.page_no,
        "rule_version": derivative.rule_version,
        "source_version": derivative.source_version,
        "content_hash": derivative.content_hash,
        "status": derivative.status,
        "status_label": DERIVED_STATUS_LABELS.get(derivative.status, derivative.status),
        "generation_cost_units": derivative.generation_cost,
        "removed_markers": derivative.removed_markers,
        "generated_at": _dt(derivative.generated_at),
    }


def delivery_dict(delivery: RecheckDelivery) -> dict:
    return {
        "delivery_id": delivery.id,
        "channel": delivery.channel,
        "channel_label": CHANNEL_LABELS.get(delivery.channel, delivery.channel),
        "page_no": delivery.page_no,
        "content_hash": delivery.content_hash,
        "rule_version": delivery.rule_version,
        "source_version": delivery.source_version,
        "detail": delivery.detail,
        "created_at": _dt(delivery.created_at),
    }


def session_dict(session: RecheckSession, views: list[RecheckSessionView] | None = None) -> dict:
    return {
        "session_id": session.id,
        "status": session.status,
        "status_label": SESSION_STATUS_LABELS.get(session.status, session.status),
        "scheduled_at": _dt(session.scheduled_at),
        "expires_at": _dt(session.expires_at),
        "identity_reverified_at": _dt(session.identity_reverified_at),
        "last_activity_at": _dt(session.last_activity_at),
        "close_reason": session.close_reason,
        "closed_at": _dt(session.closed_at),
        "resume_token": session.resume_token,
        "views": [
            {
                "view_id": view.id,
                "page_no": view.page_no,
                "action": view.action,
                "issue_id": view.issue_id,
                "created_at": _dt(view.created_at),
            }
            for view in (views or [])
        ],
    }


def reply_dict(reply: RecheckReply) -> dict:
    return {
        "reply_id": reply.id,
        "version_no": reply.version_no,
        "status": reply.status,
        "body": reply.body,
        "issued_at": _dt(reply.issued_at),
    }


def correction_dict(correction: ScoreCorrection) -> dict:
    return {
        "correction_id": correction.id,
        "issue_id": correction.issue_id,
        "point_key": correction.point_key,
        "old_score": correction.old_score,
        "new_score": correction.new_score,
        "reason": correction.reason,
        "is_simulation": correction.is_simulation,
        "status": correction.status,
        "status_label": CORRECTION_STATUS_LABELS.get(correction.status, correction.status),
        "approval_note": correction.approval_note,
        "new_publication_id": correction.new_publication_id,
        "approved_at": _dt(correction.approved_at),
    }


def erratum_dict(erratum: RecheckErratum) -> dict:
    return {
        "erratum_id": erratum.id,
        "page_no": erratum.page_no,
        "description": erratum.description,
        "old_source_version": erratum.old_source_version,
        "new_source_version": erratum.new_source_version,
        "status": erratum.status,
        "status_label": ERRATUM_STATUS_LABELS.get(erratum.status, erratum.status),
        "notified_delivery_ids": list(erratum.notified_delivery_ids or []),
        "notified_at": _dt(erratum.notified_at),
        "created_at": _dt(erratum.created_at),
    }


def proxy_dict(grant: RecheckProxyGrant) -> dict:
    return {
        "grant_id": grant.id,
        "agent_user_id": grant.agent_user_id,
        "expires_at": _dt(grant.expires_at),
        "revoked_at": _dt(grant.revoked_at),
        "revoke_reason": grant.revoke_reason,
    }


def application_dict(
    db: Session,
    application: RecheckApplication,
    *,
    include_material: bool = False,
    include_derivatives: bool = False,
    include_deliveries: bool = False,
) -> dict:
    script = db.get(Script, application.script_id)
    issues = list(
        db.execute(
            select(RecheckIssue)
            .where(RecheckIssue.application_id == application.id)
            .order_by(RecheckIssue.id)
        ).scalars()
    )
    data = {
        "application_id": application.id,
        "script_id": application.script_id,
        "script_ref": f"答卷 {script.script_code}" if script else str(application.script_id),
        "candidate_user_id": application.candidate_user_id,
        "status": application.status,
        "status_label": APPLICATION_LABELS.get(application.status, application.status),
        "reason": application.reason,
        "approved_page_nos": list(application.approved_page_nos or []),
        "rule_version": application.rule_version,
        "reject_reason": application.reject_reason,
        "withdraw_reason": application.withdraw_reason,
        "approved_at": _dt(application.approved_at),
        "withdrawn_at": _dt(application.withdrawn_at),
        "created_at": _dt(application.created_at),
        "issues": [issue_dict(issue) for issue in issues],
    }
    if include_material:
        pages = db.execute(
            select(RecheckMaterialPage)
            .where(RecheckMaterialPage.application_id == application.id)
            .order_by(RecheckMaterialPage.page_no)
        ).scalars().all()
        data["material_pages"] = [material_page_dict(page) for page in pages]
        data["workload"] = materials.generation_workload(db, application.id)
    if include_derivatives:
        derivatives = db.execute(
            select(SanitizedDerivative)
            .where(SanitizedDerivative.application_id == application.id)
            .order_by(SanitizedDerivative.page_no, SanitizedDerivative.id)
        ).scalars().all()
        data["derivatives"] = [derivative_dict(d) for d in derivatives]
    if include_deliveries:
        deliveries = db.execute(
            select(RecheckDelivery)
            .where(RecheckDelivery.application_id == application.id)
            .order_by(RecheckDelivery.id)
        ).scalars().all()
        data["deliveries"] = [delivery_dict(d) for d in deliveries]
        replies = db.execute(
            select(RecheckReply)
            .where(RecheckReply.application_id == application.id)
            .order_by(RecheckReply.version_no)
        ).scalars().all()
        data["replies"] = [reply_dict(r) for r in replies]
        sessions = db.execute(
            select(RecheckSession)
            .where(RecheckSession.application_id == application.id)
            .order_by(RecheckSession.id)
        ).scalars().all()
        data["sessions"] = [
            session_dict(
                s,
                list(
                    db.execute(
                        select(RecheckSessionView)
                        .where(RecheckSessionView.session_id == s.id)
                        .order_by(RecheckSessionView.id)
                    ).scalars()
                ),
            )
            for s in sessions
        ]
        errata = db.execute(
            select(RecheckErratum)
            .where(RecheckErratum.application_id == application.id)
            .order_by(RecheckErratum.id)
        ).scalars().all()
        data["errata"] = [erratum_dict(e) for e in errata]
        corrections = db.execute(
            select(ScoreCorrection)
            .where(ScoreCorrection.application_id == application.id)
            .order_by(ScoreCorrection.id)
        ).scalars().all()
        data["corrections"] = [correction_dict(c) for c in corrections]
        grants = db.execute(
            select(RecheckProxyGrant)
            .where(RecheckProxyGrant.application_id == application.id)
            .order_by(RecheckProxyGrant.id)
        ).scalars().all()
        data["proxy_grants"] = [proxy_dict(g) for g in grants]
    return data
