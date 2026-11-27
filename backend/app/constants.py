from __future__ import annotations

ROLE_DISPATCHER = "DISPATCHER"
ROLE_REVIEWER = "REVIEWER"
ROLE_ADJUDICATOR = "ADJUDICATOR"
ROLE_PUBLISHER = "PUBLICATION_REVIEWER"
ROLE_CANDIDATE = "CANDIDATE"
ROLE_RECHECK_OFFICER = "RECHECK_OFFICER"
ROLE_RECHECKER = "RECHECKER"

ROLE_LABELS = {
    ROLE_DISPATCHER: "派发员",
    ROLE_REVIEWER: "评阅人",
    ROLE_ADJUDICATOR: "裁定专家",
    ROLE_PUBLISHER: "发布复核员",
    ROLE_CANDIDATE: "考生",
    ROLE_RECHECK_OFFICER: "查卷批准岗",
    ROLE_RECHECKER: "复核员",
}

CAPABILITY_REVIEW = "REVIEW"
CAPABILITY_ADJUDICATE = "ADJUDICATE"

TASK_OPEN = "OPEN"
TASK_CLAIMED = "CLAIMED"
TASK_DRAFT = "DRAFT"
TASK_SUBMITTED = "SUBMITTED"
TASK_CANCELLED = "CANCELLED"

TASK_ACTIVE_STATUSES = (TASK_CLAIMED, TASK_DRAFT, TASK_SUBMITTED)

TASK_LABELS = {
    TASK_OPEN: "待领取",
    TASK_CLAIMED: "已领取",
    TASK_DRAFT: "暂存中",
    TASK_SUBMITTED: "已提交",
    TASK_CANCELLED: "已取消",
}

TASK_STATUS_LABELS = TASK_LABELS

MODE_WHOLE = "WHOLE_SCRIPT"
MODE_SPLIT = "SPLIT_POINTS"
MODE_LABELS = {MODE_WHOLE: "整卷双评", MODE_SPLIT: "拆点评阅"}

SUBMISSION_VALID = "VALID"
SUBMISSION_VOIDED = "VOIDED"

PUBLICATION_APPROVED = "APPROVED"
PUBLICATION_INVALIDATED = "INVALIDATED"

DISPUTE_OPEN = "OPEN"
DISPUTE_ASSIGNED = "ASSIGNED"
DISPUTE_ADJUDICATED = "ADJUDICATED"
DISPUTE_STALE = "STALE"
DISPUTE_SUPERSEDED = "SUPERSEDED"

DISPUTE_LABELS = {
    DISPUTE_OPEN: "待分配",
    DISPUTE_ASSIGNED: "裁定中",
    DISPUTE_ADJUDICATED: "已裁定",
    DISPUTE_STALE: "已失效",
    DISPUTE_SUPERSEDED: "已被新分歧取代",
}

SOURCE_MEAN = "MEAN"
SOURCE_ADJUDICATION = "ADJUDICATION"

POINT_INCOMPLETE = "INCOMPLETE"
POINT_NO_TASK = "NO_TASK"
POINT_ONE_SUBMISSION = "ONE_SUBMISSION"
POINT_PENDING_SUBMISSIONS = "PENDING_SUBMISSIONS"
POINT_MEAN_RESOLVED = "MEAN_RESOLVED"
POINT_DISPUTE_OPEN = "DISPUTE_OPEN"
POINT_DISPUTE_ASSIGNED = "DISPUTE_ASSIGNED"
POINT_ADJUDICATED = "ADJUDICATED"
POINT_DISPUTE_SUPERSEDED = "DISPUTE_SUPERSEDED"

POINT_STATUS_LABELS = {
    POINT_INCOMPLETE: "未完成",
    POINT_NO_TASK: "未派发任务",
    POINT_ONE_SUBMISSION: "仅一份有效评分",
    POINT_PENDING_SUBMISSIONS: "等待双评提交",
    POINT_MEAN_RESOLVED: "双评均值已定",
    POINT_DISPUTE_OPEN: "分歧待分配裁定",
    POINT_DISPUTE_ASSIGNED: "分歧裁定中",
    POINT_DISPUTE_SUPERSEDED: "旧裁定被新分歧取代",
    POINT_ADJUDICATED: "已裁定",
}

SCRIPT_DRAFT = "DRAFT"
SCRIPT_REVIEWING = "REVIEWING"
SCRIPT_READY = "READY"
SCRIPT_PUBLISHED = "PUBLISHED"

SCRIPT_LABELS = {
    SCRIPT_DRAFT: "草稿",
    SCRIPT_REVIEWING: "评阅中",
    SCRIPT_READY: "可发布",
    SCRIPT_PUBLISHED: "已发布",
}

REVIEWER_ANON_LABELS = ("评阅人甲", "评阅人乙")

# ---------------------------------------------------------------------------
# 成绩复核（考生查卷）域
# ---------------------------------------------------------------------------
# 角色常量已在文件顶部定义，此处仅保留域内业务常量。

# 争点类型：逐项选择，不允许自由发挥的“重新给分”
ISSUE_MISSED_SCORING = "MISSED_SCORING"        # 漏评
ISSUE_SUM_ERROR = "SUM_ERROR"                  # 加总错误
ISSUE_MATERIAL_OWNERSHIP = "MATERIAL_OWNERSHIP"  # 材料归属问题

ISSUE_TYPE_LABELS = {
    ISSUE_MISSED_SCORING: "漏评",
    ISSUE_SUM_ERROR: "加总错误",
    ISSUE_MATERIAL_OWNERSHIP: "材料归属问题",
}

# 可受理复核的规则边界：只核对程序性/可规则化差错，不受理主观重评
ISSUE_SCOPE_RULES = {
    ISSUE_MISSED_SCORING: "核对评分点是否存在未评作答项、评分是否覆盖细则全部要求",
    ISSUE_SUM_ERROR: "核对各点精确得分累加与一次四舍五入是否正确，不重新评判作答质量",
    ISSUE_MATERIAL_OWNERSHIP: "核对材料归属与混入页，不评价作答内容本身",
}
# 超出受理范围的主观分歧统一边界说明
SUBJECTIVE_BOUNDARY_NOTE = "主观评分尺度分歧不属于可复核范围：复核只核对漏评、加总与材料归属，不替代评阅人重新自由给分。"

# 复核申请状态
APPLICATION_DRAFT = "DRAFT"                      # 草稿（已建申请，尚未提交）
APPLICATION_SUBMITTED = "SUBMITTED"              # 已提交待批准
APPLICATION_APPROVED = "APPROVED"                # 已批准查卷
APPLICATION_REJECTED = "REJECTED"                # 批准环节驳回（不进入查卷）
APPLICATION_ANSWERED = "ANSWERED"                # 正式答复已发出
APPLICATION_WITHDRAWN = "WITHDRAWN"              # 考生撤回（未进行的预约与后续核查关闭）

APPLICATION_LABELS = {
    APPLICATION_DRAFT: "草稿",
    APPLICATION_SUBMITTED: "待批准",
    APPLICATION_APPROVED: "已批准查卷",
    APPLICATION_REJECTED: "已驳回",
    APPLICATION_ANSWERED: "已正式答复",
    APPLICATION_WITHDRAWN: "已撤回",
}

# 查卷入口
CHANNEL_STATIC = "STATIC"        # 脱敏静态材料下载
CHANNEL_ONLINE = "ONLINE"        # 受控在线查卷会话
CHANNEL_LABELS = {CHANNEL_STATIC: "静态脱敏材料", CHANNEL_ONLINE: "在线查卷会话"}

# 争点处理状态
ISSUE_RAISED = "RAISED"                  # 已提出，待核查
ISSUE_EVIDENCE_PENDING = "EVIDENCE_PENDING"  # 已看材料，需考生补证
ISSUE_UNDER_REVIEW = "UNDER_REVIEW"      # 复核员核对中
ISSUE_UPHELD = "UPHELD"                  # 异议成立（确有差错，转成绩更正流程）
ISSUE_REJECTED = "REJECTED"              # 异议不成立（含超出范围的主观分歧）
ISSUE_SUPERSEDED = "SUPERSEDED"          # 被勘误/更正覆盖

ISSUE_STATUS_LABELS = {
    ISSUE_RAISED: "已提出",
    ISSUE_EVIDENCE_PENDING: "待补证",
    ISSUE_UPHELD: "异议成立",
    ISSUE_REJECTED: "异议不成立",
    ISSUE_UNDER_REVIEW: "核查中",
    ISSUE_SUPERSEDED: "已被更正覆盖",
}

# 材料页归属
PAGE_OWN = "OWN"                  # 本人物料，可脱敏后交付
PAGE_MIXED = "MIXED"              # 混入他人页，永不交付，转归属异常核查
PAGE_OWNERSHIP_LABELS = {PAGE_OWN: "本人页", PAGE_MIXED: "混入他人页"}

# 材料页状态（准备流程）
PAGE_PENDING = "PENDING"          # 待准备
PAGE_SANITIZED = "SANITIZED"      # 已脱敏生成派生件
PAGE_QUARANTINED = "QUARANTINED"  # 归属异常隔离，禁止进入交付
PAGE_STATUS_LABELS = {
    PAGE_PENDING: "待准备",
    PAGE_SANITIZED: "已脱敏",
    PAGE_QUARANTINED: "归属异常隔离",
}

# 脱敏派生件状态
DERIVED_ACTIVE = "ACTIVE"        # 当前规则/源版本下可用
DERIVED_STALE = "STALE"          # 规则或源版本更新后失效，拒绝新下载
DERIVED_REVOKED = "REVOKED"      # 授权撤回，立即拒绝任何返回
DERIVED_STATUS_LABELS = {
    DERIVED_ACTIVE: "可用",
    DERIVED_STALE: "已过期（规则/版本更新）",
    DERIVED_REVOKED: "已撤回（授权失效）",
}

# 交付记录
DELIVERY_STATIC = "STATIC_DOWNLOAD"
DELIVERY_ONLINE_PAGE = "ONLINE_PAGE"
DELIVERY_LABELS = {DELIVERY_STATIC: "静态材料下载", DELIVERY_ONLINE_PAGE: "在线会话取页"}

# 在线会话状态
SESSION_SCHEDULED = "SCHEDULED"    # 已预约，未开始
SESSION_ACTIVE = "ACTIVE"          # 身份复验通过，进行中
SESSION_CLOSED = "CLOSED"          # 正常结束
SESSION_EXPIRED = "EXPIRED"        # 到期/断线超时关闭
SESSION_CANCELLED = "CANCELLED"    # 预约取消（撤回或工作人员取消）
SESSION_STATUS_LABELS = {
    SESSION_SCHEDULED: "已预约",
    SESSION_ACTIVE: "进行中",
    SESSION_CLOSED: "已结束",
    SESSION_EXPIRED: "已过期",
    SESSION_CANCELLED: "已取消",
}
# 进行中之后不可再索取页面的终态
SESSION_FINISHED_STATUSES = (SESSION_CLOSED, SESSION_EXPIRED, SESSION_CANCELLED)

# 会话内逐页查看记录的动作
VIEW_OPENED = "OPENED"
VIEW_MARKED_ISSUE = "MARKED_ISSUE"

# 勘误（静态材料发布后确认差错）
ERRATUM_PENDING = "PENDING"
ERRATUM_NOTIFIED = "NOTIFIED"      # 已通知全部已取件者
ERRATUM_STATUS_LABELS = {ERRATUM_PENDING: "待通知", ERRATUM_NOTIFIED: "已通知取件人"}

# 成绩更正（批准后才生效，模拟复核不得进入正式成绩）
CORRECTION_PENDING = "PENDING"
CORRECTION_APPROVED = "APPROVED"
CORRECTION_REJECTED = "REJECTED"
CORRECTION_STATUS_LABELS = {
    CORRECTION_PENDING: "待批准",
    CORRECTION_APPROVED: "已批准生效",
    CORRECTION_REJECTED: "未批准",
}

# 正式答复版本
REPLY_DRAFT = "DRAFT"
REPLY_ISSUED = "ISSUED"

# 模拟工作量：每页脱敏生成耗时 1 个可推进逻辑单位
SANITIZE_COST_PER_PAGE = 1
