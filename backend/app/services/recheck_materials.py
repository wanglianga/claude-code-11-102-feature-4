"""脱敏材料引擎（按需生成，静态下载与在线会话共用一套）。

关键安全约束：

* 源材料页（``RecheckSourcePage``）包含阅卷人编号、内部意见、其他考生混入页
  以及文字层/缩略图/附件元数据中的隐藏标记，**永远不直接返回浏览器**；
* 派生件只保留白名单字段，并对保留文本再做一次无权标记扫描（纵深防御，
  避免“先送完整原件再用遮罩藏起来”的做法）；
* 每次返回前都重新核对申请授权、派生件状态与源版本，授权撤回/规则更新
  会让派生件立即不可返回；
* 模拟工作量：每页生成计 1 个可推进逻辑单位（``generation_cost``）。
"""

from __future__ import annotations

import hashlib
import json
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..constants import (
    DERIVED_ACTIVE,
    DERIVED_REVOKED,
    DERIVED_STALE,
    PAGE_MIXED,
    PAGE_QUARANTINED,
    PAGE_SANITIZED,
    SANITIZE_COST_PER_PAGE,
)
from ..errors import conflict, forbidden, not_found
from ..models import (
    RecheckApplication,
    RecheckDelivery,
    RecheckMaterialPage,
    RecheckSourcePage,
    SanitizedDerivative,
)

# 无权内容标记：出现在源材料任何层次都必须在交付前去除
FORBIDDEN_PATTERNS: tuple[str, ...] = (
    "REVIEWER_NO:",
    "INTERNAL_ONLY:",
    "OTHER_CANDIDATE:",
    "HIDDEN_MARKER_",
)

# 各层次允许进入派生件的白名单字段；其余字段（含隐藏标记）整层剥离
LAYER_ALLOWED_KEYS: dict[str, set[str]] = {
    "text_layer": {"visible_text"},
    "thumbnail": {"image_text"},
    "attachment_meta": {"filename"},
}

REDACTION = "【已遮蔽无权内容】"


def _contains_forbidden(value: Any) -> list[str]:
    """递归收集字符串值里出现的无权标记。"""
    hits: list[str] = []
    if isinstance(value, str):
        for pattern in FORBIDDEN_PATTERNS:
            if pattern in value:
                hits.append(value)
                break
    elif isinstance(value, dict):
        for item in value.values():
            hits.extend(_contains_forbidden(item))
    elif isinstance(value, list):
        for item in value:
            hits.extend(_contains_forbidden(item))
    return hits


def _redact(text: str) -> str:
    redacted = text
    for pattern in FORBIDDEN_PATTERNS:
        while pattern in redacted:
            start = redacted.find(pattern)
            end = redacted.find(" ", start)
            if end == -1:
                end = len(redacted)
            redacted = redacted[:start] + REDACTION + redacted[end:]
    return redacted


def _sanitize_layer(layer_name: str, layer: dict) -> tuple[dict, list[str]]:
    allowed = LAYER_ALLOWED_KEYS[layer_name]
    clean: dict[str, Any] = {}
    removed: list[str] = []
    for key, value in layer.items():
        if key not in allowed:
            # 整字段剥离，记录其携带的无权标记用于核验
            removed.extend(_contains_forbidden(value))
            continue
        if isinstance(value, str):
            marker_hits = _contains_forbidden(value)
            if marker_hits:
                removed.extend(marker_hits)
                clean[key] = _redact(value)
            else:
                clean[key] = value
        else:  # 白名单内只允许字符串；非字符串一律不带出
            removed.extend(_contains_forbidden(value))
    return clean, removed


def content_hash_of(payload: dict) -> str:
    canonical = json.dumps(payload, sort_keys=True, ensure_ascii=False, default=str)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def sanitize_source_page(source: RecheckSourcePage) -> dict:
    """从源页生成脱敏派生载荷与剥离清单（纯函数，不落库）。"""
    payload: dict[str, Any] = {
        "script_code": source.origin_script_code,
        "page_no": source.page_no,
        "source_version": source.source_version,
        "layers": {},
    }
    removed_markers: dict[str, list[str]] = {}
    for layer_name in ("text_layer", "thumbnail", "attachment_meta"):
        clean, removed = _sanitize_layer(layer_name, dict(source.__dict__.get(layer_name) or {}))
        payload["layers"][layer_name] = clean
        if removed:
            removed_markers[layer_name] = removed
    payload["content_hash"] = content_hash_of({k: v for k, v in payload.items() if k != "content_hash"})

    # 纵深核验：序列化后的派生件里不得残留任何无权标记
    serialized = json.dumps(payload, ensure_ascii=False, default=str)
    leaked = [p for p in FORBIDDEN_PATTERNS if p in serialized]
    if leaked:
        raise RuntimeError(f"脱敏结果仍包含无权标记，拒绝生成派生件：{leaked}")
    return {"payload": payload, "removed_markers": removed_markers}


def _material_page(db: Session, application_id: int, page_no: int) -> RecheckMaterialPage:
    page = db.execute(
        select(RecheckMaterialPage).where(
            RecheckMaterialPage.application_id == application_id,
            RecheckMaterialPage.page_no == page_no,
        )
    ).scalar_one_or_none()
    if page is None:
        raise not_found("该页不在本申请的批准页集内", "PAGE_NOT_IN_SCOPE")
    return page


def _expire_stale_derivatives(db: Session, application: RecheckApplication, source: RecheckSourcePage) -> None:
    derivatives = db.execute(
        select(SanitizedDerivative).where(
            SanitizedDerivative.application_id == application.id,
            SanitizedDerivative.status == DERIVED_ACTIVE,
        )
    ).scalars().all()
    for derivative in derivatives:
        if (
            derivative.rule_version != application.rule_version
            or derivative.source_version != source.source_version
        ):
            derivative.status = DERIVED_STALE
            from .common import now_utc

            derivative.stale_at = now_utc()


def get_or_generate_derivative(
    db: Session,
    *,
    application: RecheckApplication,
    page_no: int,
    actor_user_id: int,
) -> SanitizedDerivative:
    """按需返回当前授权与源版本下可用的派生件，必要时现场生成（1 单位/页）。"""
    page = _material_page(db, application.id, page_no)
    if page.owner_kind == PAGE_MIXED or page.status == PAGE_QUARANTINED:
        raise conflict("该页为材料归属异常隔离页，不得交付考生", "PAGE_QUARANTINED")
    if page_no not in list(application.approved_page_nos or []):
        raise forbidden("该页不在批准查卷页集内", "PAGE_NOT_APPROVED")
    source = db.get(RecheckSourcePage, page.source_page_id)
    if source is None:
        raise not_found("源材料页不存在")

    _expire_stale_derivatives(db, application, source)
    derivative = db.execute(
        select(SanitizedDerivative).where(
            SanitizedDerivative.application_id == application.id,
            SanitizedDerivative.page_no == page_no,
            SanitizedDerivative.status == DERIVED_ACTIVE,
        )
    ).scalar_one_or_none()

    if derivative is None:
        result = sanitize_source_page(source)
        derivative = SanitizedDerivative(
            application_id=application.id,
            material_page_id=page.id,
            page_no=page_no,
            rule_version=application.rule_version,
            source_version=source.source_version,
            content_hash=result["payload"]["content_hash"],
            payload=result["payload"],
            removed_markers=result["removed_markers"],
            generation_cost=SANITIZE_COST_PER_PAGE,
            status=DERIVED_ACTIVE,
            generated_by=actor_user_id,
        )
        db.add(derivative)
        page.status = PAGE_SANITIZED
        from .common import now_utc

        page.prepared_at = now_utc()
        db.flush()
    return derivative


def assert_return_allowed(
    db: Session,
    *,
    application: RecheckApplication,
    derivative: SanitizedDerivative,
) -> None:
    """返回前最后一道授权核验：生成期间撤回/过期必须在此拦住。"""
    fresh = db.get(RecheckApplication, application.id)
    if fresh is None or fresh.status in {"WITHDRAWN", "REJECTED"}:
        derivative.status = DERIVED_REVOKED
        from .common import now_utc

        derivative.revoked_at = now_utc()
        db.flush()
        raise forbidden("查卷授权已失效，材料返回已被阻止", "AUTHORIZATION_REVOKED")
    fresh_derivative = db.get(SanitizedDerivative, derivative.id)
    if fresh_derivative is None or fresh_derivative.status != DERIVED_ACTIVE:
        raise forbidden("派生件已失效，拒绝返回旧版本", "DERIVATIVE_NOT_ACTIVE")
    if fresh_derivative.rule_version != fresh.rule_version:
        fresh_derivative.status = DERIVED_STALE
        db.flush()
        raise conflict("遮蔽规则已更新，旧派生件拒绝返回，请重新获取", "RULE_VERSION_CHANGED")


def record_delivery(
    db: Session,
    *,
    application: RecheckApplication,
    derivative: SanitizedDerivative,
    channel: str,
    actor_user_id: int,
    session_id: int | None = None,
    detail: dict | None = None,
) -> RecheckDelivery:
    delivery = RecheckDelivery(
        application_id=application.id,
        channel=channel,
        page_no=derivative.page_no,
        derivative_id=derivative.id,
        session_id=session_id,
        actor_user_id=actor_user_id,
        content_hash=derivative.content_hash,
        rule_version=derivative.rule_version,
        source_version=derivative.source_version,
        detail=detail or {},
    )
    db.add(delivery)
    db.flush()
    return delivery


def redaction_summary(removed_markers: dict) -> dict:
    """面向考生的剥离摘要：只给层次与条数，绝不回传无权内容原文。"""
    return {layer: len(markers) for layer, markers in (removed_markers or {}).items()}


def revoke_all_derivatives(db: Session, application_id: int) -> int:
    from .common import now_utc

    rows = db.execute(
        select(SanitizedDerivative).where(
            SanitizedDerivative.application_id == application_id,
            SanitizedDerivative.status == DERIVED_ACTIVE,
        )
    ).scalars().all()
    for row in rows:
        row.status = DERIVED_REVOKED
        row.revoked_at = now_utc()
    return len(rows)


def mark_derivatives_stale_for_source(db: Session, source_page_id: int) -> list[SanitizedDerivative]:
    """源材料版本更新（勘误）后，相关派生件全部过期，在线入口只能取新版本。"""
    from .common import now_utc

    rows = db.execute(
        select(SanitizedDerivative).where(
            SanitizedDerivative.status == DERIVED_ACTIVE,
            SanitizedDerivative.material_page_id.in_(
                select(RecheckMaterialPage.id).where(RecheckMaterialPage.source_page_id == source_page_id)
            ),
        )
    ).scalars().all()
    for row in rows:
        row.status = DERIVED_STALE
        row.stale_at = now_utc()
    return rows


def mark_derivatives_stale_for_rule(db: Session, application_id: int, rule_version: int) -> int:
    """遮蔽规则更新后，旧规则派生件全部 STALE，新请求只能按新规则再生成。"""
    from .common import now_utc

    rows = db.execute(
        select(SanitizedDerivative).where(
            SanitizedDerivative.application_id == application_id,
            SanitizedDerivative.status == DERIVED_ACTIVE,
        )
    ).scalars().all()
    count = 0
    for row in rows:
        if row.rule_version != rule_version:
            row.status = DERIVED_STALE
            row.stale_at = now_utc()
            count += 1
    return count


def generation_workload(db: Session, application_id: int) -> dict:
    """可数工作量统计：派生页数、实际生成页数与逻辑单位消耗。"""
    pages = db.execute(
        select(RecheckMaterialPage).where(RecheckMaterialPage.application_id == application_id)
    ).scalars().all()
    derivatives = db.execute(
        select(SanitizedDerivative).where(SanitizedDerivative.application_id == application_id)
    ).scalars().all()
    deliverable = [p for p in pages if p.owner_kind != PAGE_MIXED]
    return {
        "deliverable_page_count": len(deliverable),
        "quarantined_page_count": len(pages) - len(deliverable),
        "derivative_generated_count": len(derivatives),
        "active_derivative_count": len([d for d in derivatives if d.status == DERIVED_ACTIVE]),
        "generation_cost_units": sum(int(d.generation_cost) for d in derivatives),
    }
