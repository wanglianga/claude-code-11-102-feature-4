import { useState } from 'react'
import { api } from '../api'
import { AppShell, Badge, Card, Loading, PageHead, useApiData } from '../components'
import { useToast, useAsyncAction } from '../ui'
import type {
  RecheckApplication,
  RecheckIssueType,
  RecheckTodo,
  SanitizedMaterialResponse,
} from '../types'

interface ApplicationsResponse {
  applications: RecheckApplication[]
}

interface ResultRow {
  script_id: number
  script_ref: string
  published_score: number
}

const ISSUE_TYPES: { value: RecheckIssueType; label: string; hint: string }[] = [
  { value: 'MISSED_SCORING', label: '漏评', hint: '存在未评作答项或评分未覆盖细则要求' },
  { value: 'SUM_ERROR', label: '加总错误', hint: '各点得分累加或四舍五入有误（不重评作答质量）' },
  { value: 'MATERIAL_OWNERSHIP', label: '材料归属问题', hint: '材料页归属异常或混入他人页面' },
]

const STATUS_TONE: Record<string, string> = {
  SUBMITTED: 'amber',
  APPROVED: 'blue',
  ANSWERED: 'green',
  REJECTED: 'red',
  WITHDRAWN: 'gray',
  DRAFT: 'gray',
}

export function RecheckPage() {
  const apps = useApiData<ApplicationsResponse>('/api/candidate/recheck/applications')
  const todo = useApiData<RecheckTodo>('/api/candidate/recheck/todo')
  const results = useApiData<{ results: ResultRow[] }>('/api/candidate/results')
  const [creating, setCreating] = useState(false)

  return (
    <AppShell active="/recheck">
      <PageHead
        title="成绩复核 / 受控查卷"
        sub="逐项选择漏评、加总错误或材料归属问题。复核仅核对规则性差错，不受理重新自由给分的主观分歧；脱敏材料与在线会话都只显示经批准的本人物料。"
      />

      {todo.data && todo.data.applications.some((a) => a.todo.length > 0) && (
        <Card title="我的待办">
          {todo.data.applications.flatMap((a) =>
            a.todo.map((t, idx) => (
              <div key={`${a.application_id}-${idx}`} className="alert warn" style={{ marginBottom: 8 }}>
                申请 #{a.application_id}：{t}
              </div>
            )),
          )}
        </Card>
      )}

      <Card
        title="我的复核申请"
        actions={
          <button className="btn primary" onClick={() => setCreating((v) => !v)}>
            {creating ? '收起申请表' : '提出复核申请'}
          </button>
        }
      >
        {creating && (
          <NewApplicationForm
            results={results.data?.results ?? []}
            onDone={() => {
              setCreating(false)
              apps.reload()
              todo.reload()
            }}
          />
        )}
        {apps.loading && <Loading />}
        {apps.error && <div className="alert danger">{apps.error}</div>}
        {apps.data && apps.data.applications.length === 0 && (
          <div className="empty">暂无复核申请。成绩公布后可对本人答卷提出具体异议。</div>
        )}
        {apps.data &&
          apps.data.applications.map((app) => (
            <ApplicationCard key={app.application_id} app={app} onChanged={() => { apps.reload(); todo.reload() }} />
          ))}
      </Card>
    </AppShell>
  )
}

function NewApplicationForm({ results, onDone }: { results: ResultRow[]; onDone: () => void }) {
  const toast = useToast()
  const { busy, run } = useAsyncAction()
  const [reason, setReason] = useState('')
  const [scriptRef, setScriptRef] = useState(results[0]?.script_ref ?? '')
  const [issues, setIssues] = useState(
    [{ issue_type: 'MISSED_SCORING' as RecheckIssueType, issue_key: '', page_no: 1, point_key: '', detail: '' }],
  )

  function patch(idx: number, patch: Partial<(typeof issues)[number]>) {
    setIssues((prev) => prev.map((it, i) => (i === idx ? { ...it, ...patch } : it)))
  }

  async function submit() {
    const payload = {
      reason,
      issues: issues
        .filter((i) => i.issue_key && i.detail)
        .map((i) => ({
          issue_type: i.issue_type,
          issue_key: i.issue_key,
          page_no: i.page_no || null,
          point_key: i.point_key || null,
          detail: i.detail,
        })),
    }
    if (!reason.trim() || payload.issues.length === 0) {
      toast.push('error', '请填写申请理由并至少保留一个完整争点')
      return
    }
    const target = results.find((r) => r.script_ref === scriptRef)
    if (!target) {
      toast.push('error', '请选择一份已公布成绩的答卷')
      return
    }
    const res = await run(
      () =>
        api.post<{ application_id: number }>('/api/candidate/recheck/applications', {
          ...payload,
          script_id: target.script_id,
        }),
      '复核申请已提交',
    )
    if (res) onDone()
  }

  return (
    <div className="rule-box" style={{ marginBottom: 14 }}>
      <div className="field">
        <label>选择已公布成绩的答卷</label>
        <select className="textarea" value={scriptRef} onChange={(e) => setScriptRef(e.target.value)}>
          {results.map((r) => (
            <option key={r.script_ref} value={r.script_ref}>
              {r.script_ref}（公布分 {r.published_score}）
            </option>
          ))}
        </select>
        <div className="small-note">仅可对本人已正式公布的成绩申请复核。</div>
      </div>
      <div className="field">
        <label>申请理由</label>
        <textarea className="textarea" value={reason} onChange={(e) => setReason(e.target.value)} />
      </div>
      <label className="small muted">逐项争点（同一争点标签不可重复）</label>
      {issues.map((issue, idx) => (
        <div key={idx} className="score-item" style={{ marginBottom: 10 }}>
          <div className="row" style={{ gap: 8, flexWrap: 'wrap' }}>
            <select
              className="textarea"
              style={{ width: 160 }}
              value={issue.issue_type}
              onChange={(e) => patch(idx, { issue_type: e.target.value as RecheckIssueType })}
            >
              {ISSUE_TYPES.map((t) => (
                <option key={t.value} value={t.value}>
                  {t.label}
                </option>
              ))}
            </select>
            <input
              className="textarea"
              style={{ width: 160 }}
              placeholder="争点标签（唯一）"
              value={issue.issue_key}
              onChange={(e) => patch(idx, { issue_key: e.target.value })}
            />
            <input
              className="textarea"
              style={{ width: 110 }}
              type="number"
              min={1}
              placeholder="页码"
              value={issue.page_no}
              onChange={(e) => patch(idx, { page_no: Number(e.target.value) })}
            />
            <input
              className="textarea"
              style={{ width: 120 }}
              placeholder="评分点（可空）"
              value={issue.point_key}
              onChange={(e) => patch(idx, { point_key: e.target.value })}
            />
            {issues.length > 1 && (
              <button className="btn small" onClick={() => setIssues((prev) => prev.filter((_, i) => i !== idx))}>
                删除
              </button>
            )}
          </div>
          <div className="small-note">{ISSUE_TYPES.find((t) => t.value === issue.issue_type)?.hint}</div>
          <textarea
            className="textarea"
            placeholder="具体异议说明（至少 5 个字符）"
            value={issue.detail}
            onChange={(e) => patch(idx, { detail: e.target.value })}
          />
        </div>
      ))}
      <div className="row">
        <button
          className="btn"
          onClick={() =>
            setIssues((prev) => [
              ...prev,
              { issue_type: 'MISSED_SCORING', issue_key: '', page_no: 1, point_key: '', detail: '' },
            ])
          }
        >
          增加争点
        </button>
        <button className="btn primary" disabled={busy} onClick={submit}>
          提交申请
        </button>
      </div>
    </div>
  )
}

function ApplicationCard({ app, onChanged }: { app: RecheckApplication; onChanged: () => void }) {
  const toast = useToast()
  const { busy, run } = useAsyncAction()
  const [supplementKey, setSupplementKey] = useState<string | null>(null)
  const [supplementText, setSupplementText] = useState('')
  const [materials, setMaterials] = useState<Record<number, SanitizedMaterialResponse>>({})

  async function download(pageNo: number) {
    const res = await run(
      () =>
        api.get<SanitizedMaterialResponse>(
          `/api/candidate/recheck/applications/${app.application_id}/materials/${pageNo}`,
        ),
      `第 ${pageNo} 页脱敏材料已生成并留痕`,
    )
    if (res) {
      setMaterials((prev) => ({ ...prev, [pageNo]: res }))
      onChanged()
    }
  }

  async function withdraw() {
    const res = await run(
      () =>
        api.post(`/api/candidate/recheck/applications/${app.application_id}/withdraw`, {
          reason: '考生主动撤回复核申请',
        }),
      '申请已撤回：未开始的预约与后续核查关闭，已交付记录保留',
    )
    if (res) onChanged()
  }

  async function sendSupplement(issueKey: string) {
    if (!supplementText.trim()) {
      toast.push('error', '请填写补充内容')
      return
    }
    const res = await run(
      () =>
        api.post(`/api/candidate/recheck/applications/${app.application_id}/supplement`, {
          issue_key: issueKey,
          content: supplementText,
          evidence_ref: `candidate-note-${Date.now()}`,
        }),
      '补充异议已挂到原争点',
    )
    if (res) {
      setSupplementKey(null)
      setSupplementText('')
      onChanged()
    }
  }

  const canAccess = app.status === 'APPROVED' || app.status === 'ANSWERED'

  return (
    <div className="score-item" style={{ marginBottom: 16 }}>
      <div className="row" style={{ justifyContent: 'space-between' }}>
        <div>
          <b>申请 #{app.application_id} · {app.script_ref}</b>
          <div className="small muted">提交理由：{app.reason}</div>
        </div>
        <Badge tone={STATUS_TONE[app.status] ?? 'gray'}>{app.status_label}</Badge>
      </div>

      {app.reject_reason && <div className="alert danger" style={{ marginTop: 8 }}>驳回原因：{app.reject_reason}</div>}
      {app.withdraw_reason && <div className="alert warn" style={{ marginTop: 8 }}>撤回说明：{app.withdraw_reason}</div>}

      <table style={{ marginTop: 10 }}>
        <thead>
          <tr>
            <th>争点</th>
            <th>类型</th>
            <th>页/点</th>
            <th>状态</th>
            <th>核查与边界说明</th>
            <th></th>
          </tr>
        </thead>
        <tbody>
          {app.issues.map((issue) => (
            <tr key={issue.issue_id}>
              <td>
                <b>{issue.issue_key}</b>
                <div className="small muted">{issue.detail}</div>
                {issue.supplements.length > 0 && (
                  <div className="small-note">已补充 {issue.supplements.length} 次，最新：{issue.supplements.at(-1)?.content}</div>
                )}
              </td>
              <td>{issue.issue_type_label}</td>
              <td className="small">
                {issue.page_no ? `第${issue.page_no}页` : '—'}
                {issue.point_key ? ` / ${issue.point_key}` : ''}
              </td>
              <td><Badge tone={issue.status === 'UPHELD' ? 'green' : issue.status === 'REJECTED' ? 'red' : 'amber'}>{issue.status_label}</Badge></td>
              <td className="small">
                {issue.review_note ?? '—'}
                {issue.boundary_note && <div className="small-note">受理边界：{issue.boundary_note}</div>}
                {issue.evidence_required && <div className="alert warn" style={{ marginTop: 4 }}>待补证：{issue.evidence_note}</div>}
              </td>
              <td style={{ textAlign: 'right' }}>
                {canAccess && (
                  <button className="btn small" onClick={() => setSupplementKey(issue.issue_key)}>
                    补充异议
                  </button>
                )}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
      {supplementKey && (
        <div className="rule-box" style={{ marginTop: 8 }}>
          <label className="small">向争点 {supplementKey} 补充（答复发出前补交的证据会进入同一争点，不另开新争点）</label>
          <textarea className="textarea" value={supplementText} onChange={(e) => setSupplementText(e.target.value)} />
          <div className="row" style={{ marginTop: 6 }}>
            <button className="btn primary small" disabled={busy} onClick={() => sendSupplement(supplementKey)}>提交补充</button>
            <button className="btn small" onClick={() => setSupplementKey(null)}>取消</button>
          </div>
        </div>
      )}

      {app.material_pages && app.material_pages.length > 0 && (
        <div style={{ marginTop: 10 }}>
          <b>材料准备与交付</b>
          <div className="pill-list" style={{ marginTop: 6 }}>
            {app.material_pages.map((p) => (
              <Badge key={p.material_page_id} tone={p.owner_kind === 'MIXED' ? 'red' : p.status === 'SANITIZED' ? 'green' : 'gray'}>
                第{p.page_no}页 · {p.owner_label} · {p.status_label}
              </Badge>
            ))}
          </div>
          {app.material_pages.some((p) => p.owner_kind === 'MIXED') && (
            <div className="small-note">混入他人页已作为归属异常隔离核查，不会遮住姓名后交付，也不在批准页集内。</div>
          )}
          {app.workload && (
            <div className="small muted" style={{ marginTop: 6 }}>
              按需生成工作量：可交付 {app.workload.deliverable_page_count} 页 · 已生成派生件 {app.workload.derivative_generated_count} 页 ·
              逻辑单位 {app.workload.generation_cost_units}（每页 1 单位，未访问不生成）
            </div>
          )}
        </div>
      )}

      {canAccess && (
        <div style={{ marginTop: 10 }}>
          <b>静态脱敏材料下载</b>
          <div className="row" style={{ marginTop: 6, gap: 8, flexWrap: 'wrap' }}>
            {app.approved_page_nos.map((pageNo) => (
              <button key={pageNo} className="btn small" disabled={busy} onClick={() => download(pageNo)}>
                取第 {pageNo} 页
              </button>
            ))}
          </div>
          {Object.entries(materials).map(([pageNo, m]) => (
            <div key={pageNo} className="rule-box" style={{ marginTop: 8 }}>
              <div className="small muted">第 {m.material.page_no} 页 · 源版本 {m.material.source_version} · {m.notice}</div>
              <div>文字层：{m.material.layers.text_layer.visible_text}</div>
              <div className="small">缩略图：{m.material.layers.thumbnail.image_text}</div>
              <div className="small">附件：{m.material.layers.attachment_meta.filename}</div>
              <div className="small-note">
                已剥离无权内容（层:条数）：{Object.entries(m.redaction_summary).map(([k, v]) => `${k}=${v}`).join('，')}
              </div>
            </div>
          ))}
        </div>
      )}

      {canAccess && <SessionPanel app={app} onChanged={onChanged} />}

      {app.errata && app.errata.length > 0 && (
        <div className="alert warn" style={{ marginTop: 10 }}>
          <b>勘误通知</b>
          {app.errata.map((e) => (
            <div key={e.erratum_id} className="small" style={{ marginTop: 4 }}>
              第{e.page_no}页：{e.description}（版本 {e.old_source_version} → {e.new_source_version}，{e.status_label}）。
              已下载的旧副本无法远程收回，请以在线入口的更正版本为准。
            </div>
          ))}
        </div>
      )}

      {app.replies && app.replies.length > 0 && (
        <div style={{ marginTop: 10 }}>
          <b>正式答复（最新 v{app.replies.at(-1)?.version_no}）</b>
          {app.replies.at(-1) && (
            <div className="rule-box" style={{ marginTop: 6 }}>
              <div>{app.replies.at(-1)!.body.summary}</div>
              <div className="small-note">{app.replies.at(-1)!.body.boundary_note}</div>
              <table style={{ marginTop: 6 }}>
                <tbody>
                  {app.replies.at(-1)!.body.items.map((item) => (
                    <tr key={item.issue_key}>
                      <td><b>{item.issue_key}</b></td>
                      <td>{item.conclusion}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>
      )}

      {app.deliveries && app.deliveries.length > 0 && (
        <div className="small muted" style={{ marginTop: 8 }}>
          已交付记录（{app.deliveries.length} 条）：
          {app.deliveries.map((d) => `${d.channel_label}第${d.page_no}页`).join('；')}
        </div>
      )}

      {(app.status === 'SUBMITTED' || app.status === 'APPROVED') && (
        <div className="row" style={{ marginTop: 10 }}>
          <button className="btn" disabled={busy} onClick={withdraw}>
            撤回复核申请
          </button>
          <span className="small-note">撤回只关闭未进行的预约与后续核查，已调阅资料和已生效更正不会被抹去。</span>
        </div>
      )}
    </div>
  )
}

function SessionPanel({ app, onChanged }: { app: RecheckApplication; onChanged: () => void }) {
  const { busy, run } = useAsyncAction()
  const [token, setToken] = useState('')
  const [activeSession, setActiveSession] = useState<number | null>(null)
  const [pageMaterial, setPageMaterial] = useState<SanitizedMaterialResponse | null>(null)

  const latest = app.sessions?.at(-1)

  async function schedule() {
    const when = new Date(Date.now() + 10 * 60_000).toISOString()
    const res = await run(
      () =>
        api.post<{ session_id: number; resume_token: string }>(
          `/api/candidate/recheck/applications/${app.application_id}/sessions`,
          { scheduled_at: when, duration_minutes: 30 },
        ),
      '在线会话已预约（10 分钟后开始，有效期 30 分钟）',
    )
    if (res) {
      setToken(res.resume_token)
      onChanged()
    }
  }

  async function start() {
    const sessionId = latest?.session_id
    if (!sessionId) return
    const res = await run(
      () =>
        api.post<{ status: string }>(`/api/candidate/recheck/sessions/${sessionId}/start`, {
          resume_token: token || latest?.resume_token,
        }),
      '身份复验通过，会话进行中',
    )
    if (res) {
      setActiveSession(sessionId)
      onChanged()
    }
  }

  async function openPage(pageNo: number) {
    if (!latest) return
    const res = await run(
      () => api.get<SanitizedMaterialResponse>(`/api/candidate/recheck/sessions/${latest.session_id}/pages/${pageNo}`),
      `已在会话中打开第 ${pageNo} 页`,
    )
    if (res) {
      setPageMaterial(res)
      onChanged()
    }
  }

  async function markIssue(issueId: number, pageNo: number) {
    if (!latest) return
    await run(
      () =>
        api.post(`/api/candidate/recheck/sessions/${latest.session_id}/mark-issue`, { page_no: pageNo, issue_id: issueId }),
      '已在会话轨迹中逐项指出该问题',
    )
    onChanged()
  }

  async function close() {
    if (!latest) return
    await run(() => api.post(`/api/candidate/recheck/sessions/${latest.session_id}/close`), '会话已结束，旧会话不能再索取页面')
    setActiveSession(null)
    setPageMaterial(null)
    onChanged()
  }

  return (
    <div style={{ marginTop: 12 }}>
      <b>受控在线查卷会话</b>
      <div className="small-note">需预约与身份复验；断线可凭令牌恢复，到期自动关闭；平台不承诺阻止截图，请在会话内逐项查看。</div>
      {!latest && (
        <button className="btn small" style={{ marginTop: 6 }} disabled={busy} onClick={schedule}>预约在线会话</button>
      )}
      {latest && (
        <div className="rule-box" style={{ marginTop: 6 }}>
          <div className="row" style={{ justifyContent: 'space-between' }}>
            <span>
              会话 #{latest.session_id} · <Badge tone={latest.status === 'ACTIVE' ? 'green' : 'amber'}>{latest.status_label}</Badge>
            </span>
            <span className="small muted">有效期至 {latest.expires_at ? new Date(latest.expires_at).toLocaleString() : '—'}</span>
          </div>
          {(latest.status === 'SCHEDULED' || latest.status === 'ACTIVE') && (
            <div className="row" style={{ marginTop: 6 }}>
              <input className="textarea" placeholder="粘贴复验令牌（断线恢复也使用同一令牌）" value={token} onChange={(e) => setToken(e.target.value)} />
              <button className="btn primary small" disabled={busy} onClick={start}>
                {latest.status === 'ACTIVE' ? '身份复验并恢复会话' : '身份复验并进入'}
              </button>
            </div>
          )}
          {latest.status === 'ACTIVE' && (
            <>
              <div className="row" style={{ marginTop: 6, gap: 8, flexWrap: 'wrap' }}>
                {app.approved_page_nos.map((pageNo) => (
                  <button key={pageNo} className="btn small" disabled={busy} onClick={() => openPage(pageNo)}>
                    查看第 {pageNo} 页
                  </button>
                ))}
                <button className="btn small" disabled={busy} onClick={close}>结束会话</button>
              </div>
              {pageMaterial && (
                <div style={{ marginTop: 8 }}>
                  <div>{pageMaterial.material.layers.text_layer.visible_text}</div>
                  <div className="small-note">
                    剥离计数：{Object.entries(pageMaterial.redaction_summary).map(([k, v]) => `${k}=${v}`).join('，')}
                  </div>
                  <div className="pill-list" style={{ marginTop: 6 }}>
                    {app.issues.map((issue) => (
                      <button
                        key={issue.issue_id}
                        className="btn small"
                        disabled={busy || !issue.page_no}
                        onClick={() => markIssue(issue.issue_id, issue.page_no ?? 1)}
                      >
                        指出 {issue.issue_key}
                      </button>
                    ))}
                  </div>
                </div>
              )}
            </>
          )}
          {latest.views.length > 0 && (
            <div className="small muted" style={{ marginTop: 6 }}>
              会话轨迹：{latest.views.map((v) => `${v.action === 'OPENED' ? '打开' : '指出问题'}第${v.page_no}页`).join(' → ')}
            </div>
          )}
        </div>
      )}
      {activeSession === null && latest?.status === 'CLOSED' && (
        <div className="small-note">该会话已结束；只完成一半的查看不会自动视为争点已核对，需要时可重新预约。</div>
      )}
    </div>
  )
}
