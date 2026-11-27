"""成绩复核 / 受控查卷端到端测试。

覆盖：三处争点申请、脱敏三层去权、混入页隔离、重复争点、代理人授权到期、
半程在线会话、撤回保留交付、勘误通知与版本更替、成绩更正批准红线、
正式答复版本与考生待办、按需生成工作量、授权撤回阻断返回。
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from app.db import SessionLocal
from app.models import RecheckSession, SanitizedDerivative


# ---------------------------------------------------------------------------
# 公共脚手架：把 S-2026-001 走到已发布（P1=5、P2 裁定=3、发布分 8）
# ---------------------------------------------------------------------------
def _publish_demo_script(client, w):
    script_id = w["scripts"]["S-2026-001"]
    client.post(
        f"/api/dispatcher/scripts/{script_id}/dispatch",
        json={"mode": "SPLIT_POINTS"},
        headers=w["dispatcher"],
    )
    detail = client.get(f"/api/dispatcher/scripts/{script_id}", headers=w["dispatcher"]).json()
    tasks = {(t["point_key"], t["slot"]): t["task_id"] for t in detail["tasks"]}
    for reviewer, (point, slot), score in (
        (w["reviewers"]["a"], ("P1", "A"), 4),
        (w["reviewers"]["b"], ("P1", "B"), 6),
        (w["reviewers"]["c"], ("P2", "A"), 1),
        (w["reviewers"]["d"], ("P2", "B"), 5),
    ):
        tid = tasks[(point, slot)]
        client.post(f"/api/reviewer/tasks/{tid}/claim", headers=reviewer)
        client.post(
            f"/api/reviewer/tasks/{tid}/submit",
            json={"items": [{"point_key": point, "score": score, "comment": f"{point}-{slot} 意见"}]},
            headers=reviewer,
        )
    disputes = client.get("/api/dispatcher/disputes", headers=w["dispatcher"]).json()
    d = next(x for x in disputes if x["script_id"] == script_id and x["point_key"] == "P2")
    client.post(
        f"/api/dispatcher/disputes/{d['dispute_id']}/assign",
        json={"adjudicator_user_id": w["expert_ids"]["wu"]},
        headers=w["dispatcher"],
    )
    client.post(
        f"/api/adjudicator/disputes/{d['dispute_id']}/adjudicate",
        json={"final_score": "3", "reason": "两份意见差异过大，结合原作答取较严分数"},
        headers=w["experts"]["wu"],
    )
    preview = client.get(f"/api/publisher/scripts/{script_id}/preview", headers=w["publisher"]).json()
    r = client.post(
        f"/api/publisher/scripts/{script_id}/publish",
        json={"explanation": "双评与裁定齐备，按一次四舍五入规则正式发布。", "expected_snapshot_hash": preview["snapshot_hash"]},
        headers=w["publisher"],
    )
    assert r.status_code == 200, r.text
    return script_id


THREE_ISSUES = [
    {"issue_type": "MISSED_SCORING", "issue_key": "P1-MISSED", "page_no": 1, "point_key": "P1",
     "detail": "第一页 P1 论点段存在未评作答项，怀疑漏评"},
    {"issue_type": "MISSED_SCORING", "issue_key": "P2-MISSED", "page_no": 2, "point_key": "P2",
     "detail": "第二页 P2 论据列表疑似漏评一条"},
    {"issue_type": "SUM_ERROR", "issue_key": "SUM-TOTAL", "page_no": 2,
     "detail": "各点得分与公布总分的加总对不上，请核对加总与四舍五入"},
]


def _apply(client, w, script_id, issues=None):
    return client.post(
        "/api/candidate/recheck/applications",
        json={"script_id": script_id, "reason": "对已公布成绩有三处具体异议，申请复核查卷", "issues": issues or THREE_ISSUES},
        headers=w["candidates"]["demo"],
    )


@pytest.fixture
def published(world):
    client = world["client"]
    script_id = _publish_demo_script(client, world)
    world["officer"] = world["login"]("recheck.officer")
    world["rechecker"] = world["login"]("recheck.zhang")
    world["agent"] = world["login"]("candidate.agent")
    return world, script_id


def _approve(client, w, application_id):
    r = client.post(f"/api/recheck/applications/{application_id}/approve", headers=w["officer"])
    assert r.status_code == 200, r.text
    return r.json()


# ---------------------------------------------------------------------------
# 1. 申请与批准：页集冻结、混入页隔离、重复争点拦截
# ---------------------------------------------------------------------------
def test_application_requires_published_result(world):
    client = world["client"]
    script_id = world["scripts"]["S-2026-001"]  # 尚未发布
    r = _apply(client, world, script_id)
    assert r.status_code == 412
    assert r.json()["code"] == "RESULT_NOT_PUBLISHED"


def test_approve_freezes_page_set_and_quarantines_mixed_page(published):
    w, script_id = published
    client = w["client"]
    r = _apply(client, w, script_id)
    assert r.status_code == 200, r.text
    application_id = r.json()["application_id"]

    detail = _approve(client, w, application_id)
    assert detail["status"] == "APPROVED"
    assert detail["approved_page_nos"] == [1, 2]
    pages = {p["page_no"]: p for p in detail["material_pages"]}
    assert pages[1]["owner_kind"] == "OWN" and pages[2]["owner_kind"] == "OWN"
    assert pages[3]["owner_kind"] == "MIXED"
    assert pages[3]["status"] == "QUARANTINED"
    assert "归属异常" in pages[3]["quarantine_reason"]
    # 按需生成：批准本身不产生派生件
    assert detail["workload"]["derivative_generated_count"] == 0
    assert detail["workload"]["generation_cost_units"] == 0


def test_duplicate_issue_key_and_duplicate_application_rejected(published):
    w, script_id = published
    client = w["client"]
    dup = [
        {"issue_type": "SUM_ERROR", "issue_key": "SAME-KEY", "page_no": 1, "detail": "两个标签重复申请同一争点甲"},
        {"issue_type": "SUM_ERROR", "issue_key": "SAME-KEY", "page_no": 2, "detail": "两个标签重复申请同一争点乙"},
    ]
    r = _apply(client, w, script_id, issues=dup)
    assert r.status_code == 409 and r.json()["code"] == "DUPLICATE_ISSUE_KEY"

    r = _apply(client, w, script_id)
    assert r.status_code == 200
    # 同一答卷在首个申请办结前不能再次申请
    r2 = _apply(client, w, script_id)
    assert r2.status_code == 409 and r2.json()["code"] == "DUPLICATE_APPLICATION"


# ---------------------------------------------------------------------------
# 2. 脱敏：三层无权内容全部剥离，原件从不到达浏览器
# ---------------------------------------------------------------------------
FORBIDDEN = ("REVIEWER_NO:", "INTERNAL_ONLY:", "OTHER_CANDIDATE:", "HIDDEN_MARKER_")


def test_static_download_is_sanitized_on_all_layers(published):
    import json

    w, script_id = published
    client = w["client"]
    application_id = _apply(client, w, script_id).json()["application_id"]
    _approve(client, w, application_id)

    r = client.get(
        f"/api/candidate/recheck/applications/{application_id}/materials/1",
        headers=w["candidates"]["demo"],
    )
    assert r.status_code == 200, r.text
    body = r.json()
    serialized = json.dumps(body, ensure_ascii=False)
    for marker in FORBIDDEN:
        assert marker not in serialized, f"派生件残留无权标记 {marker}"
    material = body["material"]
    assert material["page_no"] == 1
    # 白名单字段保留，非白名单字段整体剥离
    assert set(material["layers"]["text_layer"]) == {"visible_text"}
    assert set(material["layers"]["thumbnail"]) == {"image_text"}
    assert set(material["layers"]["attachment_meta"]) == {"filename"}
    # 考生端只返回剥离计数摘要，无权内容原文不回传
    assert set(body["redaction_summary"]) == {"text_layer", "thumbnail", "attachment_meta"}
    assert all(count > 0 for count in body["redaction_summary"].values())

    # 工作人员端可核验剥离了哪些隐藏标记（原文仅留在服务端台账）
    staff_detail = client.get(f"/api/recheck/applications/{application_id}", headers=w["officer"]).json()
    server_markers = json.dumps(staff_detail["derivatives"][0]["removed_markers"], ensure_ascii=False)
    assert "REVIEWER_NO:" in server_markers and "HIDDEN_MARKER" in server_markers

    # 混页永远不可下载
    r_mixed = client.get(
        f"/api/candidate/recheck/applications/{application_id}/materials/3",
        headers=w["candidates"]["demo"],
    )
    assert r_mixed.status_code == 409 and r_mixed.json()["code"] == "PAGE_QUARANTINED"

    # 按需生成：只生成了实际访问的 1 页
    detail = client.get(f"/api/recheck/applications/{application_id}", headers=w["officer"]).json()
    assert detail["workload"]["derivative_generated_count"] == 1
    assert detail["workload"]["generation_cost_units"] == 1
    assert len(detail["deliveries"]) == 1


def test_online_session_returns_only_approved_sanitized_pages(published):
    import json

    w, script_id = published
    client = w["client"]
    application_id = _apply(client, w, script_id).json()["application_id"]
    _approve(client, w, application_id)
    cand = w["candidates"]["demo"]
    when = (datetime.now(timezone.utc) + timedelta(minutes=10)).isoformat()
    s = client.post(
        f"/api/candidate/recheck/applications/{application_id}/sessions",
        json={"scheduled_at": when, "duration_minutes": 30},
        headers=cand,
    ).json()
    session_id = s["session_id"]
    token = s["resume_token"]

    # 未复验不能取页；令牌错误被拒
    r = client.get(f"/api/candidate/recheck/sessions/{session_id}/pages/1", headers=cand)
    assert r.status_code == 409 and r.json()["code"] == "SESSION_NOT_ACTIVE"
    r = client.post(
        f"/api/candidate/recheck/sessions/{session_id}/start",
        json={"resume_token": "wrong-token"},
        headers=cand,
    )
    assert r.status_code == 403 and r.json()["code"] == "RESUME_TOKEN_INVALID"

    r = client.post(
        f"/api/candidate/recheck/sessions/{session_id}/start",
        json={"resume_token": token},
        headers=cand,
    )
    assert r.status_code == 200 and r.json()["status"] == "ACTIVE"

    page = client.get(f"/api/candidate/recheck/sessions/{session_id}/pages/2", headers=cand)
    assert page.status_code == 200
    for marker in FORBIDDEN:
        assert marker not in json.dumps(page.json(), ensure_ascii=False)

    # 会话中逐项指出问题（对应“预约会话中逐项指出问题”）
    issues = client.get(f"/api/recheck/applications/{application_id}", headers=w["officer"]).json()["issues"]
    p2_issue = next(i for i in issues if i["issue_key"] == "P2-MISSED")
    r = client.post(
        f"/api/candidate/recheck/sessions/{session_id}/mark-issue",
        json={"page_no": 2, "issue_id": p2_issue["issue_id"]},
        headers=cand,
    )
    assert r.status_code == 200

    # 只完成一半：仅看了第 2 页，结束后旧会话不能再索取第 1 页
    client.post(f"/api/candidate/recheck/sessions/{session_id}/close", headers=cand)
    r = client.get(f"/api/candidate/recheck/sessions/{session_id}/pages/1", headers=cand)
    assert r.status_code == 409 and r.json()["code"] == "SESSION_FINISHED"

    detail = client.get(f"/api/recheck/applications/{application_id}", headers=w["officer"]).json()
    session_view = detail["sessions"][0]
    assert [v["action"] for v in session_view["views"]] == ["OPENED", "MARKED_ISSUE"]


def test_expired_session_rejects_further_pages(published):
    w, script_id = published
    client = w["client"]
    application_id = _apply(client, w, script_id).json()["application_id"]
    _approve(client, w, application_id)
    cand = w["candidates"]["demo"]
    when = (datetime.now(timezone.utc) + timedelta(minutes=5)).isoformat()
    s = client.post(
        f"/api/candidate/recheck/applications/{application_id}/sessions",
        json={"scheduled_at": when, "duration_minutes": 30},
        headers=cand,
    ).json()
    client.post(
        f"/api/candidate/recheck/sessions/{s['session_id']}/start",
        json={"resume_token": s["resume_token"]},
        headers=cand,
    )
    # 模拟会话到期
    with SessionLocal() as db:
        row = db.get(RecheckSession, s["session_id"])
        row.expires_at = datetime.now(timezone.utc) - timedelta(minutes=1)
        db.commit()
    r = client.get(f"/api/candidate/recheck/sessions/{s['session_id']}/pages/1", headers=cand)
    assert r.status_code == 409 and r.json()["code"] == "SESSION_EXPIRED"


# ---------------------------------------------------------------------------
# 3. 代理人授权：有效可查、到期/撤销立即阻断
# ---------------------------------------------------------------------------
def test_proxy_grant_expiry_and_revoke(published):
    w, script_id = published
    client = w["client"]
    application_id = _apply(client, w, script_id).json()["application_id"]
    _approve(client, w, application_id)
    agent = w["agent"]

    # 已过期授权：代理人不能取材料
    past = (datetime.now(timezone.utc) - timedelta(hours=1)).isoformat()
    me = client.get("/api/auth/me", headers=agent).json()
    r = client.post(
        f"/api/recheck/applications/{application_id}/proxy-grant",
        json={"agent_user_id": me["id"], "expires_at": past},
        headers=w["officer"],
    )
    assert r.status_code == 200
    grant_id = r.json()["grant_id"]
    r = client.get(
        f"/api/candidate/recheck/applications/{application_id}/materials/1",
        headers=agent,
    )
    assert r.status_code == 403 and r.json()["code"] == "PROXY_EXPIRED"

    # 撤销过期授权后重新授予有效授权
    client.post(
        f"/api/recheck/proxy-grants/{grant_id}/revoke",
        json={"reason": "授权到期，重新办理"},
        headers=w["officer"],
    )
    future = (datetime.now(timezone.utc) + timedelta(hours=2)).isoformat()
    client.post(
        f"/api/recheck/applications/{application_id}/proxy-grant",
        json={"agent_user_id": me["id"], "expires_at": future},
        headers=w["officer"],
    )
    r = client.get(
        f"/api/candidate/recheck/applications/{application_id}/materials/1",
        headers=agent,
    )
    assert r.status_code == 200 and r.json()["access_kind"] == "PROXY"

    # 其他考生完全无权
    other = w["login"]("candidate.half")
    r = client.get(
        f"/api/candidate/recheck/applications/{application_id}/materials/1",
        headers=other,
    )
    assert r.status_code == 403


# ---------------------------------------------------------------------------
# 4. 争点核对、补证、受理边界、正式答复
# ---------------------------------------------------------------------------
def _conclude_all_issues(client, w, application_id):
    issues = client.get(f"/api/recheck/applications/{application_id}", headers=w["officer"]).json()["issues"]
    by_key = {i["issue_key"]: i for i in issues}
    client.post(
        f"/api/recheck/applications/{application_id}/issues/{by_key['P1-MISSED']['issue_id']}/review",
        json={"action": "UPHELD", "note": "核对原作答与细则，P1 确有一处漏评"},
        headers=w["rechecker"],
    )
    client.post(
        f"/api/recheck/applications/{application_id}/issues/{by_key['P2-MISSED']['issue_id']}/review",
        json={"action": "REJECTED", "note": "P2 评分已覆盖全部论据", "boundary_note": "考生主张更高分数属主观尺度分歧"},
        headers=w["rechecker"],
    )
    client.post(
        f"/api/recheck/applications/{application_id}/issues/{by_key['SUM-TOTAL']['issue_id']}/review",
        json={"action": "REJECTED", "note": "重新累加各点精确得分并四舍五入，结果与公布分一致"},
        headers=w["rechecker"],
    )
    return by_key


def test_supplement_evidence_unblocks_pending_issue_and_reply_versions(published):
    w, script_id = published
    client = w["client"]
    application_id = _apply(client, w, script_id).json()["application_id"]
    _approve(client, w, application_id)
    cand = w["candidates"]["demo"]

    # 下载后补问：补充异议挂在同一争点上，不新开重复争点
    client.get(f"/api/candidate/recheck/applications/{application_id}/materials/1", headers=cand)
    r = client.post(
        f"/api/candidate/recheck/applications/{application_id}/supplement",
        json={"issue_key": "P1-MISSED", "content": "下载材料后补充：第三段首句未被任何评分项覆盖", "evidence_ref": "static-page-1"},
        headers=cand,
    )
    assert r.status_code == 200 and len(r.json()["supplements"]) == 1

    issues = client.get(f"/api/recheck/applications/{application_id}", headers=w["officer"]).json()["issues"]
    p1 = next(i for i in issues if i["issue_key"] == "P1-MISSED")
    # 复核员先要求补证
    client.post(
        f"/api/recheck/applications/{application_id}/issues/{p1['issue_id']}/review",
        json={"action": "EVIDENCE_PENDING", "note": "需要更具体的定位", "evidence_note": "请补充段落定位"},
        headers=w["rechecker"],
    )
    todo = client.get("/api/candidate/recheck/todo", headers=cand).json()
    assert todo["applications"][0]["pending_evidence_issues"] == ["P1-MISSED"]

    # 待补证期间不能发出正式答复
    r = client.post(
        f"/api/recheck/applications/{application_id}/replies",
        json={"summary": "尝试在待补证时答复", "issue_items": [{"issue_id": i["issue_id"], "conclusion": "占位结论"} for i in issues]},
        headers=w["rechecker"],
    )
    assert r.status_code == 409 and r.json()["code"] == "ISSUES_NOT_CONCLUDED"

    # 考生补交证据后争点回到核查中，再下结论
    client.post(
        f"/api/candidate/recheck/applications/{application_id}/supplement",
        json={"issue_key": "P1-MISSED", "content": "补交证据：定位为第三段首句", "evidence_ref": "note-2"},
        headers=cand,
    )
    by_key = _conclude_all_issues(client, w, application_id)

    # 主观分歧结论必须带受理边界
    p2_view = client.get(f"/api/recheck/applications/{application_id}", headers=w["officer"]).json()
    p2_after = next(i for i in p2_view["issues"] if i["issue_key"] == "P2-MISSED")
    assert p2_after["boundary_note"] and "主观" in p2_after["boundary_note"]

    # 正式答复逐项覆盖、版本留痕
    items = [
        {"issue_id": by_key[k]["issue_id"], "conclusion": f"{k} 核查结论"}
        for k in ("P1-MISSED", "P2-MISSED", "SUM-TOTAL")
    ]
    r = client.post(
        f"/api/recheck/applications/{application_id}/replies",
        json={"summary": "三项争点均按适用规则核对完毕", "issue_items": items},
        headers=w["rechecker"],
    )
    assert r.status_code == 200 and r.json()["version_no"] == 1
    assert len(r.json()["body"]["items"]) == 3
    assert "受理范围" in r.json()["body"]["boundary_note"] or "主观" in r.json()["body"]["boundary_note"]

    # 答复后申请状态更新，考生待办显示答复版本
    detail = client.get(f"/api/recheck/applications/{application_id}", headers=w["officer"]).json()
    assert detail["status"] == "ANSWERED"
    todo = client.get("/api/candidate/recheck/todo", headers=cand).json()
    assert todo["applications"][0]["latest_reply_version"] == 1


# ---------------------------------------------------------------------------
# 5. 成绩更正：复核员不手改，批准后才生效；模拟件红线
# ---------------------------------------------------------------------------
def test_correction_requires_approval_and_simulation_blocked(published):
    w, script_id = published
    client = w["client"]
    application_id = _apply(client, w, script_id).json()["application_id"]
    _approve(client, w, application_id)
    by_key = _conclude_all_issues(client, w, application_id)
    p1_issue_id = by_key["P1-MISSED"]["issue_id"]

    # 复核员只能发起更正，不能自批
    r = client.post(
        f"/api/recheck/applications/{application_id}/issues/{p1_issue_id}/correction",
        json={"new_score": "6", "reason": "P1 漏评成立，原有效分 5 应更正为 6", "is_simulation": False},
        headers=w["rechecker"],
    )
    assert r.status_code == 200
    correction_id = r.json()["correction_id"]
    assert r.json()["old_score"] == "5.0000"

    # 复核员无权批准
    r = client.post(
        f"/api/recheck/corrections/{correction_id}/decision",
        json={"approve": True, "note": "尝试越权批准"},
        headers=w["rechecker"],
    )
    assert r.status_code == 403

    # 模拟复核更正永远不能进入正式成绩
    sim = client.post(
        f"/api/recheck/applications/{application_id}/issues/{by_key['SUM-TOTAL']['issue_id']}/correction",
        json={"reason": "模拟加总更正演示", "is_simulation": True},
        headers=w["rechecker"],
    )
    # SUM_ERROR 争点未 UPHELD，先置为成立
    assert sim.status_code == 409
    client.post(
        f"/api/recheck/applications/{application_id}/issues/{by_key['SUM-TOTAL']['issue_id']}/review",
        json={"action": "UPHELD", "note": "加总差错成立"},
        headers=w["rechecker"],
    )
    sim = client.post(
        f"/api/recheck/applications/{application_id}/issues/{by_key['SUM-TOTAL']['issue_id']}/correction",
        json={"reason": "模拟加总更正演示", "is_simulation": True},
        headers=w["rechecker"],
    )
    assert sim.status_code == 200
    r = client.post(
        f"/api/recheck/corrections/{sim.json()['correction_id']}/decision",
        json={"approve": True, "note": "尝试批准模拟件"},
        headers=w["officer"],
    )
    assert r.status_code == 409 and r.json()["code"] == "SIMULATION_NOT_APPROVABLE"

    # 正式更正批准后：旧发布失效、新发布分 9（P1 5→6，总分 8→9）
    r = client.post(
        f"/api/recheck/corrections/{correction_id}/decision",
        json={"approve": True, "note": "差错属实，批准更正"},
        headers=w["officer"],
    )
    assert r.status_code == 200 and r.json()["status"] == "APPROVED"
    results = client.get("/api/candidate/results", headers=w["candidates"]["demo"]).json()["results"]
    assert results[0]["published_score"] == 9

    overview = client.get("/api/publisher/overview", headers=w["publisher"]).json()["scripts"]
    row = next(x for x in overview if x["script_id"] == script_id)
    assert row["publication"]["status"] == "APPROVED"
    assert row["publication"]["published_score"] == 9


# ---------------------------------------------------------------------------
# 6. 勘误：旧副本不消失、在线取新版本、通知已取件者
# ---------------------------------------------------------------------------
def test_erratum_invalidates_old_derivative_and_notifies_downloaders(published):
    w, script_id = published
    client = w["client"]
    application_id = _apply(client, w, script_id).json()["application_id"]
    _approve(client, w, application_id)
    cand = w["candidates"]["demo"]
    client.get(f"/api/candidate/recheck/applications/{application_id}/materials/1", headers=cand)

    erratum = client.post(
        f"/api/recheck/applications/{application_id}/errata",
        json={"page_no": 1, "description": "第一页评分表确认一处漏评，发布勘误版本"},
        headers=w["officer"],
    )
    assert erratum.status_code == 200
    assert erratum.json()["old_source_version"] == 1
    assert erratum.json()["new_source_version"] == 2

    # 旧派生件立即 STALE，重新取件按新版本再生成
    detail = client.get(f"/api/recheck/applications/{application_id}", headers=w["officer"]).json()
    assert detail["derivatives"][0]["status"] == "STALE"
    again = client.get(
        f"/api/candidate/recheck/applications/{application_id}/materials/1",
        headers=cand,
    )
    assert again.status_code == 200
    assert again.json()["material"]["source_version"] == 2

    # 通知已取件者；已下载交付记录仍然保留（旧副本不宣称消失）
    notified = client.post(
        f"/api/recheck/errata/{erratum.json()['erratum_id']}/notify",
        headers=w["officer"],
    )
    assert notified.status_code == 200
    assert len(notified.json()["notified_delivery_ids"]) == 1
    todo = client.get("/api/candidate/recheck/todo", headers=cand).json()
    notices = todo["applications"][0]["erratum_notices"]
    assert len(notices) == 1 and notices[0]["new_source_version"] == 2
    detail = client.get(f"/api/recheck/applications/{application_id}", headers=w["officer"]).json()
    assert len(detail["deliveries"]) == 2  # 旧下载 + 新版取件均留痕


# ---------------------------------------------------------------------------
# 7. 撤回：关闭预约、停止新下载，已交付与已生效更正保留
# ---------------------------------------------------------------------------
def test_withdraw_closes_future_work_but_keeps_records(published):
    w, script_id = published
    client = w["client"]
    application_id = _apply(client, w, script_id).json()["application_id"]
    _approve(client, w, application_id)
    cand = w["candidates"]["demo"]
    client.get(f"/api/candidate/recheck/applications/{application_id}/materials/1", headers=cand)
    when = (datetime.now(timezone.utc) + timedelta(days=1)).isoformat()
    client.post(
        f"/api/candidate/recheck/applications/{application_id}/sessions",
        json={"scheduled_at": when, "duration_minutes": 30},
        headers=cand,
    )

    r = client.post(
        f"/api/candidate/recheck/applications/{application_id}/withdraw",
        json={"reason": "考生主动撤回复核申请"},
        headers=cand,
    )
    assert r.status_code == 200 and r.json()["status"] == "WITHDRAWN"
    # 已交付记录保留
    assert len(r.json()["deliveries"]) == 1
    # 未开始的预约被取消
    detail = client.get(f"/api/recheck/applications/{application_id}", headers=w["officer"]).json()
    assert detail["sessions"][0]["status"] == "CANCELLED"
    # 派生件全部撤回，新下载被阻止
    assert all(d["status"] == "REVOKED" for d in detail["derivatives"])
    r = client.get(
        f"/api/candidate/recheck/applications/{application_id}/materials/2",
        headers=cand,
    )
    assert r.status_code == 409 and r.json()["code"] == "APPLICATION_WITHDRAWN"


def test_authorization_revoked_blocks_return_before_delivery(published):
    """生成中授权撤回：返回前核验必须拦住（用先撤回再请求的可重复方式验证同一道闸门）。"""
    w, script_id = published
    client = w["client"]
    application_id = _apply(client, w, script_id).json()["application_id"]
    _approve(client, w, application_id)
    cand = w["candidates"]["demo"]
    client.post(
        f"/api/candidate/recheck/applications/{application_id}/withdraw",
        json={"reason": "取件前撤回授权"},
        headers=cand,
    )
    r = client.get(
        f"/api/candidate/recheck/applications/{application_id}/materials/1",
        headers=cand,
    )
    assert r.status_code == 409 and r.json()["code"] == "APPLICATION_WITHDRAWN"
    with SessionLocal() as db:
        assert (
            db.query(SanitizedDerivative)
            .filter(SanitizedDerivative.application_id == application_id)
            .count()
            == 0
        )


# ---------------------------------------------------------------------------
# 8. 权限边界与归属异常办理
# ---------------------------------------------------------------------------
def test_role_boundaries_and_anomaly_resolution(published):
    w, script_id = published
    client = w["client"]
    application_id = _apply(client, w, script_id).json()["application_id"]

    # 考生不能进工作人员工作台
    r = client.get("/api/recheck/applications", headers=w["candidates"]["demo"])
    assert r.status_code == 403
    # 复核员不能批准申请
    r = client.post(f"/api/recheck/applications/{application_id}/approve", headers=w["rechecker"])
    assert r.status_code == 403

    _approve(client, w, application_id)
    detail = client.get(f"/api/recheck/applications/{application_id}", headers=w["officer"]).json()
    mixed_page = next(p for p in detail["material_pages"] if p["owner_kind"] == "MIXED")
    r = client.post(
        f"/api/recheck/material-pages/{mixed_page['material_page_id']}/resolve-anomaly",
        json={"result_note": "确认该页属于 S-2026-999，已退回扫描环节重新归集，不进入本申请交付"},
        headers=w["officer"],
    )
    assert r.status_code == 200
    assert "S-2026-999" in r.json()["quarantine_reason"]


def test_reject_application_blocks_all_access(published):
    w, script_id = published
    client = w["client"]
    application_id = _apply(client, w, script_id).json()["application_id"]
    r = client.post(
        f"/api/recheck/applications/{application_id}/reject",
        json={"reason": "申请事项不属于复核受理范围"},
        headers=w["officer"],
    )
    assert r.status_code == 200 and r.json()["status"] == "REJECTED"
    r = client.get(
        f"/api/candidate/recheck/applications/{application_id}/materials/1",
        headers=w["candidates"]["demo"],
    )
    assert r.status_code == 409 and r.json()["code"] == "DOWNLOAD_NOT_OPEN"


# ---------------------------------------------------------------------------
# 9. 按需生成的可数工作量：未访问的申请不产生派生页
# ---------------------------------------------------------------------------
def test_on_demand_generation_workload_is_countable(published):
    """3 份已批申请各 2 页，仅 1 份被访问且两页都看：
    预制路线会生成 6 页；按需路线只生成 2 页，其余申请 0 派生页。"""
    from app.models import RecheckApplication as App, RecheckMaterialPage, RecheckSourcePage
    from app.services import recheck_materials as materials
    from app.constants import APPLICATION_APPROVED, PAGE_OWN, PAGE_PENDING

    w, _published_script = published
    client = w["client"]
    cand_id = client.get("/api/auth/me", headers=w["candidates"]["demo"]).json()["id"]
    # 三份不同答卷各 2 页（同一答卷只允许一个进行中申请，故跨卷模拟）
    script_ids = [w["scripts"][code] for code in ("S-2026-001", "S-2026-002", "S-2026-003")]
    with SessionLocal() as db:
        app_ids = []
        for idx, sid in enumerate(script_ids):
            source_pages = (
                db.query(RecheckSourcePage)
                .filter(RecheckSourcePage.script_id == sid, RecheckSourcePage.owner_kind == "OWN")
                .order_by(RecheckSourcePage.page_no)
                .all()
            )
            app = App(
                candidate_user_id=cand_id,
                script_id=sid,
                status=APPLICATION_APPROVED,
                reason=f"工作量模拟申请 {idx}",
                approved_page_nos=[1, 2],
                rule_version=1,
            )
            db.add(app)
            db.flush()
            for source in source_pages:
                db.add(
                    RecheckMaterialPage(
                        application_id=app.id,
                        source_page_id=source.id,
                        page_no=source.page_no,
                        owner_kind=PAGE_OWN,
                        status=PAGE_PENDING,
                    )
                )
            app_ids.append(app.id)
        db.commit()

        accessed = db.get(App, app_ids[0])
        for page_no in (1, 2):
            materials.get_or_generate_derivative(
                db, application=accessed, page_no=page_no, actor_user_id=cand_id
            )
        db.commit()
        workloads = [materials.generation_workload(db, app_id) for app_id in app_ids]

    # 被访问的申请：2 个派生页、2 个逻辑单位
    assert workloads[0]["derivative_generated_count"] == 2
    assert workloads[0]["generation_cost_units"] == 2
    assert workloads[0]["active_derivative_count"] == 2
    # 未访问的两份申请：0 派生页（按需路线不为闲置申请耗生成与存储）
    assert all(workload["derivative_generated_count"] == 0 for workload in workloads[1:])
    assert all(workload["generation_cost_units"] == 0 for workload in workloads[1:])
    # 可交付页总数仍按批准页集计数（每份 2 页，混页不计）
    assert all(workload["deliverable_page_count"] == 2 for workload in workloads)


# ---------------------------------------------------------------------------
# 10. 规则更新：旧派生件拒绝新下载，合法已交付记录保留
# ---------------------------------------------------------------------------
def test_rule_version_bump_expires_derivatives_but_keeps_deliveries(published):
    w, script_id = published
    client = w["client"]
    cand = w["candidates"]["demo"]
    application_id = _apply(client, w, script_id).json()["application_id"]
    _approve(client, w, application_id)
    first = client.get(
        f"/api/candidate/recheck/applications/{application_id}/materials/1",
        headers=cand,
    )
    assert first.status_code == 200 and first.json()["material"]["source_version"] == 1

    r = client.post(
        f"/api/recheck/applications/{application_id}/rule-version",
        json={"reason": "遮蔽规则更新：扩大阅卷人编号遮蔽范围"},
        headers=w["officer"],
    )
    assert r.status_code == 200 and r.json()["rule_version"] == 2
    assert r.json()["derivatives"][0]["status"] == "STALE"

    # 再次取件按新规则重新生成；旧的合法交付记录仍然保留
    again = client.get(
        f"/api/candidate/recheck/applications/{application_id}/materials/1",
        headers=cand,
    )
    assert again.status_code == 200
    detail = client.get(f"/api/recheck/applications/{application_id}", headers=w["officer"]).json()
    assert len(detail["deliveries"]) == 2
    active = [d for d in detail["derivatives"] if d["status"] == "ACTIVE"]
    assert len(active) == 1 and active[0]["rule_version"] == 2
