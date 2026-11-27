"""工作人员端：查卷批准岗与复核员的复核工作台。"""

from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from ..constants import ROLE_RECHECK_OFFICER, ROLE_RECHECKER
from ..db import get_db
from ..models import User
from ..schemas import (
    AnomalyResolveRequest,
    CorrectionApprovalRequest,
    CorrectionRequest,
    ErratumRequest,
    IssueReplyRequest,
    IssueReviewRequest,
    ProxyGrantRequest,
    RejectApplicationRequest,
    RuleVersionRequest,
    WithdrawRequest,
)
from ..security import require_roles
from ..services import recheck as workflow
from ..services import recheck_access as access
from ..services import recheck_serializers as serializers

router = APIRouter(prefix="/api/recheck", tags=["复核工作台"])

_staff = require_roles(ROLE_RECHECK_OFFICER, ROLE_RECHECKER)
_officer = require_roles(ROLE_RECHECK_OFFICER)
_rechecker = require_roles(ROLE_RECHECKER)


@router.get("/applications")
def list_applications(db: Session = Depends(get_db), user: User = Depends(_staff)) -> dict:
    return {"applications": workflow.staff_list(db, user)}


@router.get("/applications/{application_id}")
def application_detail(
    application_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(_staff),
) -> dict:
    application = workflow._get_application_staff(db, application_id)
    return serializers.application_dict(
        db,
        application,
        include_material=True,
        include_derivatives=True,
        include_deliveries=True,
    )


# --- 查卷批准岗 -----------------------------------------------------------
@router.post("/applications/{application_id}/approve")
def approve(
    application_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(_officer),
) -> dict:
    application = workflow.approve_application(db, actor=user, application_id=application_id)
    return serializers.application_dict(db, application, include_material=True)


@router.post("/applications/{application_id}/reject")
def reject(
    application_id: int,
    payload: RejectApplicationRequest,
    db: Session = Depends(get_db),
    user: User = Depends(_officer),
) -> dict:
    application = workflow.reject_application(
        db, actor=user, application_id=application_id, reason=payload.reason
    )
    return serializers.application_dict(db, application)


@router.post("/material-pages/{material_page_id}/resolve-anomaly")
def resolve_anomaly(
    material_page_id: int,
    payload: AnomalyResolveRequest,
    db: Session = Depends(get_db),
    user: User = Depends(_officer),
) -> dict:
    page = workflow.resolve_ownership_anomaly(
        db,
        actor=user,
        material_page_id=material_page_id,
        result_note=payload.result_note,
    )
    return serializers.material_page_dict(page)


@router.post("/applications/{application_id}/rule-version")
def bump_rule_version(
    application_id: int,
    payload: RuleVersionRequest,
    db: Session = Depends(get_db),
    user: User = Depends(_officer),
) -> dict:
    application = workflow.bump_rule_version(
        db, actor=user, application_id=application_id, reason=payload.reason
    )
    return serializers.application_dict(
        db, application, include_material=True, include_derivatives=True, include_deliveries=True
    )


@router.post("/applications/{application_id}/proxy-grant")
def grant_proxy(
    application_id: int,
    payload: ProxyGrantRequest,
    db: Session = Depends(get_db),
    user: User = Depends(_officer),
) -> dict:
    grant = access.grant_proxy(
        db,
        actor=user,
        application_id=application_id,
        agent_user_id=payload.agent_user_id,
        expires_at=payload.expires_at,
    )
    return serializers.proxy_dict(grant)


@router.post("/proxy-grants/{grant_id}/revoke")
def revoke_proxy(
    grant_id: int,
    payload: WithdrawRequest,
    db: Session = Depends(get_db),
    user: User = Depends(_officer),
) -> dict:
    grant = access.revoke_proxy(db, actor=user, grant_id=grant_id, reason=payload.reason)
    return serializers.proxy_dict(grant)


@router.post("/applications/{application_id}/errata")
def create_erratum(
    application_id: int,
    payload: ErratumRequest,
    db: Session = Depends(get_db),
    user: User = Depends(_officer),
) -> dict:
    erratum = workflow.create_erratum(
        db,
        actor=user,
        application_id=application_id,
        page_no=payload.page_no,
        description=payload.description,
    )
    return serializers.erratum_dict(erratum)


@router.post("/errata/{erratum_id}/notify")
def notify_erratum(
    erratum_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(_officer),
) -> dict:
    erratum = workflow.notify_erratum(db, actor=user, erratum_id=erratum_id)
    return serializers.erratum_dict(erratum)


@router.post("/corrections/{correction_id}/decision")
def decide_correction(
    correction_id: int,
    payload: CorrectionApprovalRequest,
    db: Session = Depends(get_db),
    user: User = Depends(_officer),
) -> dict:
    correction = workflow.decide_correction(
        db,
        actor=user,
        correction_id=correction_id,
        approve=payload.approve,
        note=payload.note,
    )
    return serializers.correction_dict(correction)


# --- 复核员 ---------------------------------------------------------------
@router.post("/applications/{application_id}/issues/{issue_id}/review")
def review_issue(
    application_id: int,
    issue_id: int,
    payload: IssueReviewRequest,
    db: Session = Depends(get_db),
    user: User = Depends(_rechecker),
) -> dict:
    issue = workflow.review_issue(
        db,
        actor=user,
        application_id=application_id,
        issue_id=issue_id,
        action=payload.action,
        note=payload.note,
        boundary_note=payload.boundary_note,
        evidence_note=payload.evidence_note,
    )
    return serializers.issue_dict(issue)


@router.post("/applications/{application_id}/issues/{issue_id}/correction")
def request_correction(
    application_id: int,
    issue_id: int,
    payload: CorrectionRequest,
    db: Session = Depends(get_db),
    user: User = Depends(_rechecker),
) -> dict:
    correction = workflow.request_correction(
        db,
        actor=user,
        application_id=application_id,
        issue_id=issue_id,
        new_score=payload.new_score,
        reason=payload.reason,
        is_simulation=payload.is_simulation,
    )
    return serializers.correction_dict(correction)


@router.post("/applications/{application_id}/replies")
def issue_reply(
    application_id: int,
    payload: IssueReplyRequest,
    db: Session = Depends(get_db),
    user: User = Depends(_rechecker),
) -> dict:
    reply = workflow.issue_reply(
        db,
        actor=user,
        application_id=application_id,
        summary=payload.summary,
        issue_items=[item.model_dump() for item in payload.issue_items],
    )
    return serializers.reply_dict(reply)
