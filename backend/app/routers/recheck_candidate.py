"""考生端：复核申请、补充异议、撤回、静态取件、在线会话与待办。"""

from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from ..db import get_db
from ..models import User
from ..schemas import (
    MarkIssueRequest,
    RecheckApplicationRequest,
    ScheduleSessionRequest,
    SupplementRequest,
    WithdrawRequest,
)
from ..security import require_roles
from ..services import recheck as workflow
from ..services import recheck_access as access
from ..services import recheck_serializers as serializers

router = APIRouter(prefix="/api/candidate/recheck", tags=["考生成绩复核"])

_candidate = require_roles("CANDIDATE")


@router.get("/todo")
def todo(db: Session = Depends(get_db), user: User = Depends(_candidate)) -> dict:
    return access.candidate_todo(db, user)


@router.get("/applications")
def my_applications(db: Session = Depends(get_db), user: User = Depends(_candidate)) -> dict:
    from ..models import RecheckApplication
    from sqlalchemy import select

    rows = db.execute(
        select(RecheckApplication)
        .where(RecheckApplication.candidate_user_id == user.id)
        .order_by(RecheckApplication.id)
    ).scalars().all()
    return {
        "applications": [
            serializers.application_dict(
                db,
                app,
                include_material=True,
                include_derivatives=True,
                include_deliveries=True,
            )
            for app in rows
        ]
    }


@router.post("/applications")
def create_application(
    payload: RecheckApplicationRequest,
    db: Session = Depends(get_db),
    user: User = Depends(_candidate),
) -> dict:
    application = workflow.create_application(
        db,
        actor=user,
        script_id=payload.script_id,
        reason=payload.reason,
        issues=[item.model_dump() for item in payload.issues],
    )
    return serializers.application_dict(db, application, include_material=True)


@router.post("/applications/{application_id}/supplement")
def supplement(
    application_id: int,
    payload: SupplementRequest,
    db: Session = Depends(get_db),
    user: User = Depends(_candidate),
) -> dict:
    issue = workflow.supplement_issue(
        db,
        actor=user,
        application_id=application_id,
        issue_key=payload.issue_key,
        content=payload.content,
        evidence_ref=payload.evidence_ref,
    )
    return serializers.issue_dict(issue)


@router.post("/applications/{application_id}/withdraw")
def withdraw(
    application_id: int,
    payload: WithdrawRequest,
    db: Session = Depends(get_db),
    user: User = Depends(_candidate),
) -> dict:
    application = workflow.withdraw_application(
        db, actor=user, application_id=application_id, reason=payload.reason
    )
    return serializers.application_dict(db, application, include_deliveries=True)


@router.get("/applications/{application_id}/materials/{page_no}")
def download_material(
    application_id: int,
    page_no: int,
    db: Session = Depends(get_db),
    user: User = Depends(_candidate),
) -> dict:
    return access.download_page(
        db, actor=user, application_id=application_id, page_no=page_no
    )


@router.post("/applications/{application_id}/sessions")
def schedule_session(
    application_id: int,
    payload: ScheduleSessionRequest,
    db: Session = Depends(get_db),
    user: User = Depends(_candidate),
) -> dict:
    session = access.schedule_session(
        db,
        actor=user,
        application_id=application_id,
        scheduled_at=payload.scheduled_at,
        duration_minutes=payload.duration_minutes,
    )
    return serializers.session_dict(session)


@router.post("/sessions/{session_id}/start")
def start_session(
    session_id: int,
    payload: dict,
    db: Session = Depends(get_db),
    user: User = Depends(_candidate),
) -> dict:
    token = str(payload.get("resume_token") or "")
    session = access.start_session(
        db, actor=user, session_id=session_id, resume_token=token
    )
    return serializers.session_dict(session)


@router.get("/sessions/{session_id}/pages/{page_no}")
def open_page(
    session_id: int,
    page_no: int,
    db: Session = Depends(get_db),
    user: User = Depends(_candidate),
) -> dict:
    return access.open_session_page(
        db, actor=user, session_id=session_id, page_no=page_no
    )


@router.post("/sessions/{session_id}/mark-issue")
def mark_issue(
    session_id: int,
    payload: MarkIssueRequest,
    db: Session = Depends(get_db),
    user: User = Depends(_candidate),
) -> dict:
    view = access.mark_session_issue(
        db,
        actor=user,
        session_id=session_id,
        page_no=payload.page_no,
        issue_id=payload.issue_id,
    )
    return {"view_id": view.id, "action": view.action, "page_no": view.page_no, "issue_id": view.issue_id}


@router.post("/sessions/{session_id}/close")
def close_session(
    session_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(_candidate),
) -> dict:
    session = access.close_session(db, actor=user, session_id=session_id)
    return serializers.session_dict(session)
