# 盲评协作平台

考试中心的盲评协作平台：派发员、评阅人、裁定专家、发布复核员与考生各司其职。
核心约束是**每份答卷的评分点相互独立双评**，**提交前双方互不可见**，**分歧交未参与该点评阅的第三人裁定**，
**发布前必须双评齐备且裁定结案**，**发布分只做一次十进制四舍五入**。

技术栈：React 19 + TypeScript + Vite（前端）、FastAPI + SQLAlchemy 2 + PostgreSQL 18 + PyJWT（后端）。

---

## 一键启动（Docker Compose）

```bash
docker compose up --build
```

> 交付内容包含可一键启动的 `docker-compose.yml` 与前后端 Dockerfile（PostgreSQL + FastAPI + nginx）。
> **本开发环境未安装 Docker，因此 compose 未在此环境实际执行**；下方“本地开发”路径、后端 API、
> 前端构建与全部自动化测试均已实际执行验证。

- 前端：<http://localhost:8080>
- 后端 API：<http://localhost:8000/api/health>
- 接口文档（FastAPI 自动 OpenAPI 3.0.3 + Swagger UI）：<http://localhost:8000/docs>、<http://localhost:8000/openapi.json>
  仓库内另有一份静态导出：`docs/openapi.json`（58 个路径，OpenAPI 3.0.3，含 24 条成绩复核路由）。
  本地后端直接提供 Swagger UI；容器模式下 nginx 已把 `/docs`、`/openapi.json` 反代到后端。

首次启动后端会自动建 schema/表并写入演示数据（匿名卷、评分细则、账号、资格与身份映射）。
`docker compose down -v` 可清空数据卷重新开始。

## 本地开发（不使用 Docker）

容器内已预装 Python 3.12、Node 22、PostgreSQL 18。

```bash
# 1. 数据库（容器内已自带，库/用户/密码均为 ccdev）
#    默认连接串：postgresql+psycopg://ccdev:ccdev@127.0.0.1:5432/blind_review
psql -h 127.0.0.1 -U ccdev -d ccdev -c 'create database blind_review'   # 如不存在

# 2. 后端
cd backend
/opt/python-3.12/bin/python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
cp .env.example .env        # 可按需修改 JWT_SECRET / DATABASE_URL
.venv/bin/uvicorn app.main:app --host 127.0.0.1 --port 8000

# 3. 前端（另开一个终端）
cd frontend
npm install
npm run dev                 # http://127.0.0.1:5173，/api 已代理到 8000
```

前端生产构建：`npm run build`（产物在 `frontend/dist`）。

## 演示账号

口令统一为 `Passw0rd!`（仅用于隔离开发/演示环境，**不是**生产配置）。
登录页列出全部账号，点击即可直接登录；也可在 `GET /api/meta/accounts` 查看。

| 角色 | 账号 | 说明 |
| --- | --- | --- |
| 派发员 | `dispatch.li` | 主派发员 |
| 派发员 | `dispatch.zhao` | 第二个派发员，用于“争用最后一位裁定专家”演示 |
| 评阅人 | `reviewer.a` / `reviewer.b` / `reviewer.c` / `reviewer.d` | 四位评阅人，样例两点评分点均有资格 |
| 评阅人 | `reviewer.alias` | **与 `reviewer.a` 属于同一人员**的第二个账号（用于“同一人不能双账号同点评阅”演示） |
| 裁定专家 | `expert.wu` / `expert.qian` | 均有两点评分点裁定资格 |
| 发布复核员 | `publisher.sun` | 未齐清单 / 发布预览 / 批准发布 |
| 查卷批准岗 | `recheck.officer` | 复核申请批准/驳回、允许页集冻结、混入页归属异常、代理人授权、勘误通知、成绩更正批准 |
| 复核员 | `recheck.zhang` | 逐项核对争点、受理边界说明、发起成绩更正、出具正式答复 |
| 考生 | `candidate.demo`（C-2026-0001） | 对应匿名卷 S-2026-001（复核主样例：两页三处异议，材料夹含一页他人混入页） |
| 考生 | `candidate.half`（C-2026-0002） | 对应匿名卷 S-2026-002（半分步长案例） |
| 考生 | `candidate.edge`（C-2026-0003） | 对应匿名卷 S-2026-003（边缘总分案例） |
| 考生 | `candidate.three`（C-2026-0004） | 对应匿名卷 S-2026-004 |
| 考生 | `candidate.agent`（C-2026-0099） | 代理人账号，无本人答卷，用于演示代理人授权到期/撤销 |

演示数据：

- `S-2026-001`：两点细则（P1 论点与结构 / P2 证据与表达，均满分 10、步长 1、预计 6/2 分钟）
- `S-2026-002`、`S-2026-003`：两点细则（H1/H2，满分 10、**步长 0.5**）
- `S-2026-004`：两点细则（P1/P2，步长 1）
- 同一科目下 `RB-ESSAY-2P`（步长 1）与 `RB-ESSAY-HALF`（步长 0.5）两份细则，分数上限与步长均来自细则，不写死。
- 每份答卷的源材料夹建 2 个本人页（`OWN`），文字层、缩略图、附件元数据三层都带模拟无权内容（`REVIEWER_NO:` 阅卷人编号、`INTERNAL_ONLY:` 内部意见、`HIDDEN_MARKER_*` 隐藏标记）；`S-2026-001` 额外有第 3 页 `MIXED` 混入页（实际属于 `S-2026-999`，含 `OTHER_CANDIDATE:` 标记），用于归属异常核查演示。

---

## 验证方式

### 自动化测试（50 项，已实际执行：50 passed）

```bash
cd backend
TEST_DATABASE_URL=postgresql+psycopg://ccdev:ccdev@127.0.0.1:5432/blind_review_test \
  .venv/bin/python -m pytest tests/ -q
# => 50 passed
```

覆盖内容：

| 文件 | 验证点 |
| --- | --- |
| `tests/test_scoring.py` | 4.5+6 精确均值 5.25（不先取整）；10.50→11、10.25→10、10.75→11；显式验证非银行家舍入（10.5→11）；步长/上限校验；裁定必须在范围内 |
| `tests/test_workflow.py` | 两点样例全过程（P1 4/6→5；P2 1/5→裁定→3→发布 8）；双评提交前互相不可见；同人双账号同点被拒；重复提交被拒；步长与越界评分点被拒；暂存→提交；资格撤销阻断提交；**任务取消后旧提交作废**；资格撤销使已提交评分作废；两位派发员争用最后一位专家（一人 409、专家释放后可再分配）；裁定资格撤销释放进行中的裁定；**发布后新分歧使已发布结果失效**；整卷任务必须覆盖全部评分点 |
| `tests/test_allocation.py` | 整卷 2 任务/8 分钟 vs 拆点 4 任务/6 分钟的预计；重复账号不放大合格人数（按人员计数）；跨卷“最后一位专家”被两位派发员争用（其一 409，专家释放后可再分配）；整卷与拆点在同一组分数下得到相同评分结果（P1 均值、P2 分歧） |
| `tests/test_privacy.py` | 派发/评阅接口不含考生身份；考生访问员工接口 403；拆点任务只见本点作答与细则；发布快照被篡改/过期时拒绝发布；缺评不按 0 补足；裁定人不得为该点评阅人；发布后原始评阅意见仍保留 |
| `tests/test_recheck.py`（16 项） | 未公布成绩不能申请；批准冻结允许页集且**混入页隔离**；重复争点标签/重复申请 409；静态取件三层（文字层/缩略图/附件元数据）无权标记全部剥离、白名单外字段整体剥离、派生件无任何 `REVIEWER_NO:/INTERNAL_ONLY:/OTHER_CANDIDATE:/HIDDEN_MARKER_` 残留；在线会话复验令牌、只返回批准页、半程结束后旧会话拒取后续页、到期自动失效；**代理人授权到期 403/撤销后重授可用/他人 403**；下载后补充异议挂原争点、待补证阻止正式答复、补交证据回核查、主观分歧必带受理边界、答复逐项覆盖且版本留痕；复核员不能自批更正、**模拟件批准被红线拦截**、正式更正批准后旧发布失效且新发布分更新（8→9）；勘误使旧派生件 STALE、在线只出新版、按旧源版本通知已取件者且交付记录保留；**规则版本升级后旧派生件 STALE 且重新取件按新规则生成、合法交付记录保留**；撤回取消未开始预约、撤回全部派生件并阻止新下载但保留已交付记录；归属异常办理；**按需生成可数工作量（3 份已批申请仅 1 份访问 → 只生成 2 派生页/2 逻辑单位，闲置申请 0 生成）** |

### 端到端演示脚本（已实际跑通）

需一个干净库上运行（脚本会派发 S-2026-001 与 S-2026-002）：

```bash
# 重置演示库（按需）
psql -h 127.0.0.1 -U ccdev -d ccdev -c 'drop database if exists blind_review' -c 'create database blind_review'
cd backend && .venv/bin/uvicorn app.main:app --port 8000 &
.venv/bin/python scripts/demo_flow.py --base http://127.0.0.1:8000
```

实际输出要点：

- `S-2026-001`：P1 = (4+6)/2 = **5.0000**（差值 2 ≤ 阈值 2，取均值）；P2 = 1 与 5（差值 4 > 2）→ 分歧 → 指派专家 → 裁定 3；精确总分 **8.0000** → 发布 **8**。
- `S-2026-002`：H1、H2 均为 (4.5+6)/2 = **5.2500**；精确总分 **10.5000** → 发布 **11**。

### 成绩复核 / 受控查卷演示脚本（已实际跑通）

`scripts/demo_recheck.py` 会先自行把 S-2026-001 走到已发布，再演示完整查卷链路（实际执行输出已核对）：

```bash
# 在干净库上启动后端后执行
.venv/bin/python scripts/demo_recheck.py --base http://127.0.0.1:8000
```

实测覆盖：三处争点申请 → 批准冻结页集 `[1,2]` 且第 3 页混入页隔离 → 静态脱敏取件（三层剥离计数返回、无权原文不回传）→ 下载后补问 → 在线会话复验/看第 2 页/逐项指出 P2 争点/半程结束 → 代理人到期 `403 PROXY_EXPIRED` → 复核员逐项结论（主观分歧带受理边界）→ 模拟更正 `409 SIMULATION_NOT_APPROVABLE` → 正式更正批准重新发布 → 勘误版本 `1→2` 且通知 1 条旧版本交付 → 正式答复 v1 → 考生待办汇总。

### 手工验证清单（界面，需在浏览器中操作）

1. **派发（整卷 vs 拆点）**：`dispatch.li` → 派发工作台 → 选中 S-2026-001。整卷双评显示 2 个任务 / 8 分钟；拆点评阅显示 4 个任务 / 6 分钟。选择其一后保存方案。
2. **评阅与盲评边界**：以 `reviewer.a`、`reviewer.b` 领取同一评分点的两个槽位，分别提交后再各自刷新——双评齐备前看不到对方分数/意见，齐备后方可看到一条匿名意见；拆点任务只显示本点作答片段。
3. **同一人双账号**：以 `reviewer.a` 领一个 P1 槽后，用 `reviewer.alias` 领另一个 P1 槽 → 页面报“同一人”冲突。
4. **暂存/提交/取消**：评阅页可暂存草稿（状态“暂存中”），提交后状态“已提交”且不能重复提交；派发页可对任务“取消 / 取消并重建”，取消已提交任务会提示旧提交作废。
5. **裁定**：`dispatch.li` → 分歧裁定分配 → 指派 `expert.wu`；以 `expert.wu` 打开裁定事项，看到作答原文 + 两份匿名意见 + 该点范围 0–10，提交超范围分会被拒，须填写理由。
6. **发布**：`publisher.sun` → 未齐清单显示缺双评/未结裁定的匿名卷；已齐备的卷可“发布预览”，界面列出每点来源（均值/裁定）、精确得分、精确总分与一次性四舍五入说明；批准后填入解释。
7. **发布后新分歧**：发布后对已发布卷的某点做“取消并重建”并重新提交不同分数 → 该点回到“分歧待分配”，原发布记录变为“已失效”，再次发布被拒直到重新裁定。
8. **争用最后专家**：两个派发员同时把同一专家指派给两个不同分歧，后提交者收到 409（专家正忙），前一项裁定后可再分配。
9. **资格撤销**：资格管理页选择“评阅资格”撤销 `reviewer.a` 的 P1 资格 → 其相关任务被取消、未提交草稿无法提交；若该点已提交则退回“仅一份有效评分”。选择“裁定资格”撤销 `expert.wu` 的 P2 资格 → 其进行中的该点裁定事项回到“待分配”，可由 `expert.qian` 接手；被撤销者再被指派将被拒。
10. **考生查询**：`candidate.demo` → 我的成绩只显示本人已批准分数与解释；`candidate.half` 看不到他人成绩。
11. **复核全流程（界面）**：先按步骤 1–6 把 S-2026-001 发布；`candidate.demo` → 成绩复核/查卷 → 对该卷提出三处争点（漏评×2、加总×1）；`recheck.officer` 批准后可见允许页集 `[1,2]` 与第 3 页混入页隔离；考生分别走“静态取第 1 页后补问”和“预约在线会话→复验→看第 2 页→逐项指出 P2 争点→半程结束”；`recheck.zhang` 逐项核查（主观分歧驳回时填写受理边界）、对 P1 发起成绩更正；`recheck.officer` 试批准模拟更正被拒、批准正式更正后考生成绩由 8 变 9；建立第 1 页勘误并通知取件人，考生待办出现勘误与补证提醒；最后复核员发出逐项正式答复。
12. **代理人与撤回（界面）**：批准岗给 `candidate.agent` 授予一个已到期授权，代理人取件收到 403；撤销后改授有效授权可取件；考生撤回申请后未开始预约被取消、新下载被阻止，但已交付记录仍在。

> 说明：本环境无可用浏览器（缺少 Chromium 依赖的系统库），界面清单为待人工执行的步骤；
> 上述后端行为已由 50 项自动化测试与 `scripts/demo_flow.py`、`scripts/demo_recheck.py` 实际跑通覆盖。

---

## 设计说明（派发与提交边界）

### 两种派发方式的边界

- **整卷双评（WHOLE_SCRIPT）**：一份卷只建 2 个任务（甲/乙槽），各覆盖全部评分点；同一份卷同一时间只有两名评阅人。预计耗时 = 各点预计时间之和（样例 6+2=8 分钟）。任务数量少、上下文连续；提交时必须覆盖全部评分点，任一缺失即 `MISSING_POINTS`。
- **拆点评阅（SPLIT_POINTS）**：每点建 2 个任务（甲/乙槽），可指派更多合格人员并行；样例两点 → 4 个任务，预计 6 分钟出齐。每个任务**材料范围严格限定在本点**：只返回本点作答片段与该点评分细则，提交其他评分点直接 `POINT_OUT_OF_SCOPE`；单点任务缺分即 `MISSING_POINTS`。任务组合变多，但每点的“两个独立评分”规则与整卷模式完全一致，裁定规则也不变。

不完整结果处理：任务带 `status`（待领取 `OPEN` / 已领取 `CLAIMED` / 暂存 `DRAFT` / 已提交 `SUBMITTED` / 已取消 `CANCELLED`），取消任务会作废其已存提交（`SUBMISSION_VOIDED`）；点状态、未齐清单、发布校验都基于**当前有效任务的有效提交**，而不是历史上是否存在过提交。

### 评分与裁定

- 每个评分点独立校验：分值 ≥ 0、≤ 细则 `max_score`、必须是 `step` 的整数倍、最多两位小数。
- 两个有效独立评分：`|a-b| ≤ diff_threshold` → 取精确均值 `(a+b)/2`；`> diff_threshold` → 生成分歧，指派一位**未参与该点评阅**、具该点 `ADJUDICATE` 资格的专家裁定。裁定分必须在 `0..max_score` 内并填写理由（≥5 字符）。
- 同一时刻每位专家只承担一项进行中的裁定（不同卷的争用同样拒绝）。
- 有效评分数 < 2 时点状态为“仅一份有效评分/等待双评”，绝不按 0 补足。

### 发布精度

- 各点有效分以 `Decimal` 精确保存，双评均值保存精确值（4 位小数，如 `5.2500`）。
- 发布时先**累加各点精确得分**得到 `exact_total`，再对**非负总分**做**一次**十进制四舍五入：小数部分 `<0.5` 舍、`≥0.5` 进 1（非银行家舍入，非逐点取整）。
- 发布记录同时保存精确总分与发布整数分，供复核；考生的原始评阅意见与各点分数不被总分覆盖。
- 发布接口要求先读取预览，并携带 `expected_snapshot_hash`；若复核期间评分快照发生变化或预览未确认，则拒绝并提示刷新。发布后若该卷评分材料发生变化（如新分歧），已发布记录标记“已失效”，须重新裁定后重新发布。

### 身份隔离

- 考生身份存于 `identity` schema（`persons/users/candidates/candidate_identity_map`），答题与评分材料存于 `review` schema。
- 派发员与评阅人接口从不联查身份映射表，输出只含“匿名卷 + 卷号”。
- 考生查询只返回本人已批准成绩与已批准解释，不返回评分点、评阅意见、他人信息。
- 判重按**人员**（`person_id`）而非账号执行，`reviewer.alias` 与 `reviewer.a` 共享人员，无法完成同点评阅。

## 设计说明（成绩复核 / 受控查卷）

复核数据独立存于 `recheck` schema，与评阅、身份 schema 分离。全流程角色：考生 → 查卷批准岗（`RECHECK_OFFICER`）→ 复核员（`RECHECKER`）。

### 流程与受理边界

1. **复核申请**：只能对本人**已正式公布**的成绩提出；逐项选择 `MISSED_SCORING`（漏评）/ `SUM_ERROR`（加总错误）/ `MATERIAL_OWNERSHIP`（材料归属），每项有唯一 `issue_key`，同标签重复申请与同卷并行申请均被 409 拦截。打开页面不等于接受结论，结论只以正式答复为准。
2. **查卷批准**：批准岗冻结该申请的**允许页集** `approved_page_nos`；材料夹中的混入他人页（`MIXED`）永不进入页集，直接 `QUARANTINED` 隔离并转归属异常核查，不能只遮住姓名就交付。驳回的申请不能查卷。
3. **材料准备（按需生成，单一引擎服务两个入口）**：选择**按需生成**路线而非预制——首次访问时按“已批准页集 + 遮蔽规则版本 + 源版本”现场生成脱敏派生件，每页计 **1 个可推进逻辑单位**（`SANITIZE_COST_PER_PAGE`）。静态下载与在线会话共用 `services/recheck_materials.py` 同一引擎，不维护两套准备逻辑；未访问的申请 0 派生页、0 存储（测试中 3 份已批申请仅 1 份访问 → 只生成 2 页）。代价是首次进入需要等待生成。
4. **争点核对与正式答复**：复核员只按适用规则核对原评分与作答；主观尺度分歧必须写明受理边界（`SUBJECTIVE_BOUNDARY_NOTE`），**不直接手改成绩**。可要求考生补证（`EVIDENCE_PENDING`），待补证期间不能发正式答复；补交证据追加在同一争点的 `supplements` 上，不新开重复争点。正式答复必须逐项覆盖全部争点，发出后不可改，只可追加新版本。
5. **成绩更正**：异议成立（`UPHELD`）且非归属类争点才能发起更正；复核员只能发起，批准岗批准后才生效——旧发布置为 `INVALIDATED`，按更正后各点精确分重新累加、一次四舍五入生成新发布。**模拟更正（`is_simulation=true`）在批准接口被硬性拒绝（`SIMULATION_NOT_APPROVABLE`），永远不能进入正式成绩**。
6. **撤回**：只关闭未开始的预约（`SCHEDULED → CANCELLED`）、停止后续核查并撤回全部派生件；已调阅交付记录、已生效更正不抹去。

### 脱敏与“不先送原件”的实现

- 源材料页 `RecheckSourcePage` 保留完整原件（三层各自携带无权内容与隐藏标记），**任何考生接口都不返回源表数据**。
- 脱敏采用**白名单 + 递归标记扫描**：每层只放行白名单字段（文字层 `visible_text`、缩略图 `image_text`、附件元数据 `filename`），其余字段整体剥离；放行文本再做 `REVIEWER_NO: / INTERNAL_ONLY: / OTHER_CANDIDATE: / HIDDEN_MARKER_` 扫描与遮蔽；生成后对完整派生件再做一次残留断言（纵深防御），不采用“把完整原件送到浏览器再用 CSS 遮罩”的方式。
- 剥离的无权原文仅存在服务端派生件台账 `removed_markers`（工作人员可核验），考生端只返回**计数摘要** `redaction_summary`，避免原文经响应外泄。

### 派生件生命周期与两个查卷入口

- 派生件状态：`ACTIVE` / `STALE`（规则版本或源版本更新）/ `REVOKED`（授权撤回）。每次返回前都执行 `assert_return_allowed`：重新核对申请状态、派生件状态与规则版本，生成期间撤回也会在返回前拦住。规则版本由批准岗通过“升级规则版本”显式提升（旧派生件立即 `STALE`，再取件按新规则重新生成）。
- **静态入口**：可反复阅读、离线补充说明；已下载副本无法远程收回——发布勘误时只把旧派生件置 `STALE`、向旧源版本的取件人发勘误通知，不宣称旧副本消失。
- **在线入口**：必须预约并凭 `resume_token` 通过身份复验才能 `ACTIVE`；逐页取页、每次都重新授权核验，终态（关闭/过期/取消）会话不能再索取后续页面，断线可在有效期内凭令牌恢复，到期自动 `EXPIRED`；平台不承诺阻止截图。勘误后在线入口只能取当前批准页的新版本，历史会话轨迹保留。
- 所有取件都写 `RecheckDelivery`（渠道、页、内容哈希、规则/源版本），“全包已下载”不等于“三项已核对”——争点状态以复核结论与正式答复为准，会话查看轨迹单独留痕。
- 代理人授权 `RecheckProxyGrant` 带到期时间，到期或撤销后任何取件立即 403。

## 目录结构

```
backend/
  app/
    main.py            FastAPI 应用、异常处理、健康检查
    config.py db.py security.py schemas.py errors.py constants.py
    models.py          identity / review / recheck 三个 schema 的 ORM 模型
    scoring.py         Decimal 精确算分、步长/上限校验、一次性四舍五入
    seed.py            演示数据（匿名卷、源材料页含隐藏标记/混入页、账号、资格、身份映射）
    services/          dispatch 派发 · review 评阅 · resolution 点状态推导
                       adjudication 裁定 · publication 发布 · qualification 资格
                       recheck 复核工作流 · recheck_materials 脱敏引擎/派生件生命周期
                       recheck_access 静态取件/在线会话/代理人 · recheck_serializers 序列化
    routers/           auth · dispatcher · reviewer · adjudicator · publisher · candidate
                       recheck_staff 工作人员工作台 · recheck_candidate 考生查卷
  tests/               test_scoring · test_workflow · test_privacy · test_allocation · test_recheck
  scripts/demo_flow.py 端到端演示脚本（盲评主流程）
  scripts/demo_recheck.py 端到端演示脚本（成绩复核/受控查卷全链路）
frontend/
  src/                 角色页面：派发/资格/分歧分配、评阅/评分、裁定、发布、考生成绩、
                       考生复核查卷（Recheck.tsx）、复核工作台（RecheckWorkbench.tsx）
docker-compose.yml     一键启动（PostgreSQL + 后端 + 前端 nginx）
```

## 重置演示数据

- Docker：`docker compose down -v && docker compose up --build`
- 本地：删除 `blind_review` 数据库后重启后端即可重新建表并种子化：

```bash
psql -h 127.0.0.1 -U ccdev -d ccdev -c 'drop database if exists blind_review' -c 'create database blind_review'
```

> 发布复核页展示的“精确总分 → 发布分”说明由后端 `rounding_note` 给出，例如
> `精确总分 10.50：小数部分 0.50 ≥ 0.5，进 1 → 11`，避免界面自行做第二次舍入。
