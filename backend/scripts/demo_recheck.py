"""成绩复核 / 受控查卷端到端演示。

用法（先在全新数据库上启动后端）：
    python scripts/demo_recheck.py [--base http://127.0.0.1:8000]

前置：本脚本自行把 S-2026-001 走完双评/裁定/发布（P1=5、P2 裁定=3、发布分 8），
随后演示：
  1. 三处争点复核申请（漏评×2、加总错误×1）与重复争点拦截；
  2. 批准时冻结允许页集 [1,2]，第 3 页混入他人页隔离为归属异常；
  3. 静态脱敏取件（文字层/缩略图/附件元数据三层去权，隐藏标记不外露）；
  4. 下载后补充异议、在线会话复验/逐项指出问题/半程结束；
  5. 代理人授权到期拦截；勘误通知与在线更正版本；
  6. 争点结论与受理边界、正式答复版本、成绩更正批准红线（模拟件不进正式成绩）。
"""

from __future__ import annotations

import argparse
import json
import sys
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone

PASSWORD = "Passw0rd!"


class Client:
    def __init__(self, base: str) -> None:
        self.base = base.rstrip("/")
        self.tokens: dict[str, str] = {}

    def login(self, username: str) -> None:
        body = self._call("POST", "/api/auth/login", {"username": username, "password": PASSWORD}, token=None)
        self.tokens[username] = body["access_token"]

    def _call(self, method: str, path: str, payload=None, token: str | None = None):
        data = None if payload is None else json.dumps(payload).encode()
        req = urllib.request.Request(self.base + path, data=data, method=method)
        if data is not None:
            req.add_header("Content-Type", "application/json")
        if token:
            req.add_header("Authorization", f"Bearer {token}")
        try:
            with urllib.request.urlopen(req, timeout=20) as resp:
                raw = resp.read().decode()
                return json.loads(raw) if raw else None
        except urllib.error.HTTPError as exc:
            raw = exc.read().decode()
            raise RuntimeError(f"{exc.code} {raw}") from exc

    def call(self, username: str, method: str, path: str, payload=None):
        return self._call(method, path, payload, token=self.tokens.get(username))


def say(step: str, data=None) -> None:
    print(f"\n== {step}")
    if data is not None:
        print(json.dumps(data, ensure_ascii=False, indent=2))


def publish_demo_script(c: Client) -> int:
    scripts = c.call("dispatch.li", "GET", "/api/dispatcher/scripts")
    sid = next(s["script_id"] for s in scripts if s["script_ref"].endswith("S-2026-001"))
    c.call("dispatch.li", "POST", f"/api/dispatcher/scripts/{sid}/dispatch", {"mode": "SPLIT_POINTS"})
    detail = c.call("dispatch.li", "GET", f"/api/dispatcher/scripts/{sid}")
    tasks = {(t["point_key"], t["slot"]): t["task_id"] for t in detail["tasks"]}
    for user, point, slot, score in (
        ("reviewer.a", "P1", "A", 4), ("reviewer.b", "P1", "B", 6),
        ("reviewer.c", "P2", "A", 1), ("reviewer.d", "P2", "B", 5),
    ):
        tid = tasks[(point, slot)]
        c.call(user, "POST", f"/api/reviewer/tasks/{tid}/claim")
        c.call(user, "POST", f"/api/reviewer/tasks/{tid}/submit",
               {"items": [{"point_key": point, "score": score, "comment": f"{point}-{slot} 意见"}]})
    disputes = c.call("dispatch.li", "GET", "/api/dispatcher/disputes")
    d = next(x for x in disputes if x["script_id"] == sid and x["point_key"] == "P2")
    c.call("dispatch.li", "POST", f"/api/dispatcher/disputes/{d['dispute_id']}/assign",
           {"adjudicator_user_id": _user_id(c, "expert.wu")})
    c.call("expert.wu", "POST", f"/api/adjudicator/disputes/{d['dispute_id']}/adjudicate",
           {"final_score": "3", "reason": "两份意见差异过大，结合原作答取较严分数"})
    preview = c.call("publisher.sun", "GET", f"/api/publisher/scripts/{sid}/preview")
    published = c.call("publisher.sun", "POST", f"/api/publisher/scripts/{sid}/publish",
                       {"explanation": "双评与裁定齐备，按一次四舍五入规则正式发布。",
                        "expected_snapshot_hash": preview["snapshot_hash"]})
    say("前置流程完成：S-2026-001 已发布", published)
    return sid


def _user_id(c: Client, username: str) -> int:
    req = urllib.request.Request(
        c.base + "/api/auth/me",
        headers={"Authorization": f"Bearer {c.tokens[username]}"},
    )
    return json.load(urllib.request.urlopen(req))["id"]


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser()
    parser.add_argument("--base", default="http://127.0.0.1:8000")
    args = parser.parse_args()
    c = Client(args.base)
    for user in (
        "dispatch.li", "publisher.sun", "reviewer.a", "reviewer.b", "reviewer.c", "reviewer.d",
        "expert.wu", "recheck.officer", "recheck.zhang", "candidate.demo", "candidate.agent",
    ):
        c.login(user)

    sid = publish_demo_script(c)

    issues = [
        {"issue_type": "MISSED_SCORING", "issue_key": "P1-MISSED", "page_no": 1, "point_key": "P1",
         "detail": "第一页 P1 论点段存在未评作答项，怀疑漏评"},
        {"issue_type": "MISSED_SCORING", "issue_key": "P2-MISSED", "page_no": 2, "point_key": "P2",
         "detail": "第二页 P2 论据列表疑似漏评一条"},
        {"issue_type": "SUM_ERROR", "issue_key": "SUM-TOTAL", "page_no": 2,
         "detail": "各点得分与公布总分的加总对不上，请核对加总与四舍五入"},
    ]
    app = c.call("candidate.demo", "POST", "/api/candidate/recheck/applications",
                 {"script_id": sid, "reason": "对已公布成绩有三处具体异议，申请复核查卷", "issues": issues})
    app_id = app["application_id"]
    say("考生提交三处争点的复核申请", {"application_id": app_id, "issues": [i["issue_key"] for i in app["issues"]]})

    approved = c.call("recheck.officer", "POST", f"/api/recheck/applications/{app_id}/approve")
    say("批准查卷：允许页集冻结，混入页隔离",
        {"approved_page_nos": approved["approved_page_nos"],
         "material_pages": [{"page": p["page_no"], "owner": p["owner_kind"], "status": p["status_label"]}
                            for p in approved["material_pages"]],
         "workload": approved["workload"]})

    page1 = c.call("candidate.demo", "GET", f"/api/candidate/recheck/applications/{app_id}/materials/1")
    say("静态脱敏取件第 1 页（派生件，原件不外发）",
        {"layers": page1["material"]["layers"], "redaction_summary": page1["redaction_summary"]})

    c.call("candidate.demo", "POST", f"/api/candidate/recheck/applications/{app_id}/supplement",
           {"issue_key": "P1-MISSED", "content": "下载后补问：第三段首句未被任何评分项覆盖", "evidence_ref": "static-page-1"})

    when = (datetime.now(timezone.utc) + timedelta(minutes=5)).isoformat()
    session = c.call("candidate.demo", "POST", f"/api/candidate/recheck/applications/{app_id}/sessions",
                     {"scheduled_at": when, "duration_minutes": 30})
    c.call("candidate.demo", "POST", f"/api/candidate/recheck/sessions/{session['session_id']}/start",
           {"resume_token": session["resume_token"]})
    page2 = c.call("candidate.demo", "GET",
                   f"/api/candidate/recheck/sessions/{session['session_id']}/pages/2")
    p2_issue = next(i for i in approved["issues"] if i["issue_key"] == "P2-MISSED")
    c.call("candidate.demo", "POST", f"/api/candidate/recheck/sessions/{session['session_id']}/mark-issue",
           {"page_no": 2, "issue_id": p2_issue["issue_id"]})
    c.call("candidate.demo", "POST", f"/api/candidate/recheck/sessions/{session['session_id']}/close")
    say("在线会话：复验后看第 2 页、逐项指出 P2 争点，半程结束",
        {"opened_source_version": page2["material"]["source_version"]})

    # 代理人授权到期演示
    agent_id = _user_id(c, "candidate.agent")
    past = (datetime.now(timezone.utc) - timedelta(hours=1)).isoformat()
    c.call("recheck.officer", "POST", f"/api/recheck/applications/{app_id}/proxy-grant",
           {"agent_user_id": agent_id, "expires_at": past})
    try:
        c.call("candidate.agent", "GET", f"/api/candidate/recheck/applications/{app_id}/materials/2")
        say("异常：到期代理竟可取件")
    except RuntimeError as exc:
        say("代理人授权到期被拦截", str(exc))

    # 复核员逐项核查
    detail = c.call("recheck.officer", "GET", f"/api/recheck/applications/{app_id}")
    by_key = {i["issue_key"]: i for i in detail["issues"]}
    c.call("recheck.zhang", "POST",
           f"/api/recheck/applications/{app_id}/issues/{by_key['P1-MISSED']['issue_id']}/review",
           {"action": "UPHELD", "note": "核对原作答与细则，P1 确有一处漏评"})
    c.call("recheck.zhang", "POST",
           f"/api/recheck/applications/{app_id}/issues/{by_key['P2-MISSED']['issue_id']}/review",
           {"action": "REJECTED", "note": "P2 评分已覆盖全部论据",
            "boundary_note": "考生主张更高分数属主观尺度分歧，不在复核受理范围"})
    c.call("recheck.zhang", "POST",
           f"/api/recheck/applications/{app_id}/issues/{by_key['SUM-TOTAL']['issue_id']}/review",
           {"action": "REJECTED", "note": "重新累加并四舍五入，与公布分一致"})

    correction = c.call("recheck.zhang", "POST",
                        f"/api/recheck/applications/{app_id}/issues/{by_key['P1-MISSED']['issue_id']}/correction",
                        {"new_score": "6", "reason": "P1 漏评成立，原有效分 5 应更正为 6", "is_simulation": False})
    sim = c.call("recheck.zhang", "POST",
                 f"/api/recheck/applications/{app_id}/issues/{by_key['SUM-TOTAL']['issue_id']}/review",
                 {"action": "UPHELD", "note": "演示用：将加总争点置为成立以登记模拟更正"})
    sim = c.call("recheck.zhang", "POST",
                 f"/api/recheck/applications/{app_id}/issues/{by_key['SUM-TOTAL']['issue_id']}/correction",
                 {"reason": "模拟加总更正", "is_simulation": True})
    try:
        c.call("recheck.officer", "POST", f"/api/recheck/corrections/{sim['correction_id']}/decision",
               {"approve": True, "note": "尝试批准模拟件"})
    except RuntimeError as exc:
        say("模拟复核更正被红线拦截，不进入正式成绩", str(exc))
    decided = c.call("recheck.officer", "POST",
                     f"/api/recheck/corrections/{correction['correction_id']}/decision",
                     {"approve": True, "note": "差错属实，批准更正并重新发布"})
    say("正式更正批准后重新发布", {"correction_status": decided["status"],
                                  "new_publication_id": decided["new_publication_id"]})

    # 勘误：旧派生件过期、通知已取件者
    erratum = c.call("recheck.officer", "POST", f"/api/recheck/applications/{app_id}/errata",
                     {"page_no": 1, "description": "第一页评分表确认一处漏评，发布勘误版本"})
    notified = c.call("recheck.officer", "POST", f"/api/recheck/errata/{erratum['erratum_id']}/notify")
    say("勘误建立并通知旧版本取件者（旧副本不宣称消失）",
        {"versions": f"{erratum['old_source_version']} -> {erratum['new_source_version']}",
         "notified_deliveries": len(notified["notified_delivery_ids"])})

    # 正式答复
    detail = c.call("recheck.officer", "GET", f"/api/recheck/applications/{app_id}")
    reply = c.call("recheck.zhang", "POST", f"/api/recheck/applications/{app_id}/replies",
                   {"summary": "三项争点均按适用规则核对完毕",
                    "issue_items": [{"issue_id": i["issue_id"], "conclusion": f"{i['issue_key']} 核查结论"}
                                    for i in detail["issues"]]})
    say("正式答复发出（逐项覆盖、版本留痕）", {"version_no": reply["version_no"], "items": len(reply["body"]["items"])})
    say("考生待办", c.call("candidate.demo", "GET", "/api/candidate/recheck/todo"))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
