import { useState } from 'react'
import { api } from '../api'
import { AppShell, Badge, Card, Loading, PageHead, useApiData } from '../components'
import { useAsyncAction } from '../ui'
import { useAuth } from '../auth'
import type { RecheckApplication, RecheckIssue } from '../types'

interface ListResponse {
  applications: RecheckApplication[]
}

const APP_TONE: Record<string, string> = {
  SUBMITTED: 'amber',
  APPROVED: 'blue',
  ANSWERED: 'green',
  REJECTED: 'red',
  WITHDRAWN: 'gray',
}

export function RecheckWorkbench() {
  const list = useApiData<ListResponse>('/api/recheck/applications')
  const { user } = useAuth()
  const [activeId, setActiveId] = useState<number | null>(null)
  const isOfficer = user?.role === 'RECHECK_OFFICER'

  return (
    <AppShell active="/recheck-work">
      <PageHead
        title="成绩复核工作台"
        sub={
          isOfficer
            ? '查卷批准岗：批准/驳回申请、冻结允许页集、办理混入页归属异常、代理人授权、勘误通知与成绩更正批准。'
            : '复核员：按适用规则逐项核对原评分与作答，主观分歧写明受理边界，不直接手改成绩；确有差错发起更正并出具正式答复。'
        }
      />
      <div className="grid2" style={{ alignItems: 'start' }}>
        <Card title="复核申请列表">
          {list.loading && <Loading />}
          {list.error && <div className="alert danger">{list.error}</div>}
          {list.data && list.data.applications.length === 0 && <div className="empty">暂无复核申请。</div>}
          {list.data &&
            list.data.applications.map((app) => (
              <div
                key={app.application_id}
                className="score-item"
                style={{ cursor: 'pointer', borderColor: activeId === app.application_id ? 'var(--primary)' : undefined }}
                onClick={() => setActiveId(app.application_id)}
              >
                <div className="row" style={{ justifyContent: 'space-between' }}>
                  <b>#{app.application_id} {app.script_ref}</b>
                  <Badge tone={APP_TONE[app.status] ?? 'gray'}>{app.status_label}</Badge>
                </div>
                <div className="small muted">
                  争点 {app.issues.length} 项 · 可交付 {app.workload?.deliverable_page_count ?? 0} 页 ·
                  隔离 {app.workload?.quarantined_page_count ?? 0} 页 · 已生成派生件 {app.workload?.derivative_generated_count ?? 0} 页
                </div>
              </div>
            ))}
        </Card>

        {activeId === null ? (
          <Card title="申请详情"><div className="empty">请选择左侧申请。</div></Card>
        ) : (
          <ApplicationDetail key={activeId} applicationId={activeId} isOfficer={isOfficer} onChanged={list.reload} />
        )}
      </div>
    </AppShell>
  )
}

function ApplicationDetail({
  applicationId,
  isOfficer,
  onChanged,
}: {
  applicationId: number
  isOfficer: boolean
  onChanged: () => void
}) {
  const detail = useApiData<RecheckApplication>(`/api/recheck/applications/${applicationId}`)
  if (detail.loading) return <Card title="申请详情"><Loading /></Card>
  if (detail.error || !detail.data) return <Card title="申请详情"><div className="alert danger">{detail.error}</div></Card>
  const app = detail.data
  const reload = () => {
    detail.reload()
    onChanged()
  }

  return (
    <Card title={`申请 #${app.application_id} · ${app.script_ref}`} hint={app.status_label}>
      <div className="small muted" style={{ marginBottom: 8 }}>申请理由：{app.reason}</div>

      {isOfficer && app.status === 'SUBMITTED' && <OfficerDecide app={app} onChanged={reload} />}

      <h3>材料准备台账（按需生成）</h3>
      <table>
        <thead>
          <tr><th>页</th><th>归属</th><th>状态</th><th>隔离/核查说明</th><th></th></tr>
        </thead>
        <tbody>
          {app.material_pages?.map((p) => (
            <tr key={p.material_page_id}>
              <td>第{p.page_no}页</td>
              <td><Badge tone={p.owner_kind === 'MIXED' ? 'red' : 'green'}>{p.owner_label}</Badge></td>
              <td>{p.status_label}</td>
              <td className="small">{p.quarantine_reason ?? '—'}</td>
              <td>
                {isOfficer && p.owner_kind === 'MIXED' && <AnomalyResolve pageId={p.material_page_id} onChanged={reload} />}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
      {app.workload && (
        <div className="small muted" style={{ marginTop: 6 }}>
          工作量：可交付 {app.workload.deliverable_page_count} 页 · 已生成 {app.workload.derivative_generated_count} 派生页 ·
          逻辑单位 {app.workload.generation_cost_units} · ACTIVE {app.workload.active_derivative_count}
        </div>
      )}

      <h3 style={{ marginTop: 14 }}>争点逐项核查</h3>
      {app.issues.map((issue) => (
        <IssueRow key={issue.issue_id} issue={issue} app={app} isOfficer={isOfficer} onChanged={reload} />
      ))}

      {!isOfficer && <ReplyComposer app={app} onChanged={reload} />}

      {isOfficer && <CorrectionDecisions app={app} onChanged={reload} />}
      {isOfficer && <RuleVersionPanel app={app} onChanged={reload} />}
      {isOfficer && <ProxyPanel app={app} onChanged={reload} />}
      {isOfficer && <ErratumPanel app={app} onChanged={reload} />}

      <h3 style={{ marginTop: 14 }}>派生件 / 交付 / 会话轨迹</h3>
      <table>
        <thead><tr><th>派生件</th><th>状态</th><th>版本</th><th>剥离标记（服务端留痕）</th></tr></thead>
        <tbody>
          {app.derivatives?.map((d) => (
            <tr key={d.derivative_id}>
              <td>第{d.page_no}页</td>
              <td><Badge tone={d.status === 'ACTIVE' ? 'green' : 'red'}>{d.status_label}</Badge></td>
              <td className="small">规则 v{d.rule_version} / 源 v{d.source_version}</td>
              <td className="small">{Object.entries(d.removed_markers).map(([k, v]) => `${k}×${v.length}`).join('，') || '无'}</td>
            </tr>
          ))}
        </tbody>
      </table>
      <div className="small muted" style={{ marginTop: 6 }}>
        交付记录：
        {(app.deliveries ?? []).map((d) => `${d.channel_label}第${d.page_no}页(源v${d.source_version})`).join('；') || '暂无'}
      </div>
      {app.sessions?.map((s) => (
        <div key={s.session_id} className="small" style={{ marginTop: 4 }}>
          会话 #{s.session_id} {s.status_label}：
          {s.views.map((v) => `${v.action === 'OPENED' ? '打开' : '指出问题'}第${v.page_no}页`).join(' → ') || '无查看'}
        </div>
      ))}

      {app.replies && app.replies.length > 0 && (
        <div className="rule-box" style={{ marginTop: 8 }}>
          <b>已发正式答复 v{app.replies.at(-1)?.version_no}</b>
          <div className="small">{app.replies.at(-1)?.body.summary}</div>
        </div>
      )}
      {app.corrections && app.corrections.length > 0 && (
        <div className="small muted" style={{ marginTop: 6 }}>
          成绩更正：
          {app.corrections.map((c) => `#${c.correction_id}${c.is_simulation ? '(模拟)' : ''} ${c.status_label}`).join('；')}
        </div>
      )}
    </Card>
  )
}

function OfficerDecide({ app, onChanged }: { app: RecheckApplication; onChanged: () => void }) {
  const { busy, run } = useAsyncAction()
  const [reason, setReason] = useState('')
  return (
    <div className="rule-box" style={{ marginBottom: 10 }}>
      <div className="row">
        <button
          className="btn primary"
          disabled={busy}
          onClick={async () => {
            const r = await run(() => api.post(`/api/recheck/applications/${app.application_id}/approve`), '已批准：允许页集冻结，混入页转归属异常')
            if (r) onChanged()
          }}
        >
          批准查卷
        </button>
      </div>
      <div className="field" style={{ marginTop: 8 }}>
        <textarea className="textarea" placeholder="驳回原因（如驳回）" value={reason} onChange={(e) => setReason(e.target.value)} />
        <button
          className="btn"
          disabled={busy || reason.length < 3}
          onClick={async () => {
            const r = await run(() => api.post(`/api/recheck/applications/${app.application_id}/reject`, { reason }), '已驳回申请')
            if (r) onChanged()
          }}
        >
          驳回申请
        </button>
      </div>
    </div>
  )
}

function AnomalyResolve({ pageId, onChanged }: { pageId: number; onChanged: () => void }) {
  const { busy, run } = useAsyncAction()
  const [note, setNote] = useState('')
  return (
    <div>
      <input className="textarea" placeholder="归属核查结论" value={note} onChange={(e) => setNote(e.target.value)} />
      <button
        className="btn small"
        disabled={busy || note.length < 3}
        onClick={async () => {
          const r = await run(() => api.post(`/api/recheck/material-pages/${pageId}/resolve-anomaly`, { result_note: note }), '归属异常已办结')
          if (r) onChanged()
        }}
      >
        办结异常
      </button>
    </div>
  )
}

function IssueRow({
  issue,
  app,
  isOfficer,
  onChanged,
}: {
  issue: RecheckIssue
  app: RecheckApplication
  isOfficer: boolean
  onChanged: () => void
}) {
  const { busy, run } = useAsyncAction()
  const [note, setNote] = useState('')
  const [boundary, setBoundary] = useState('')
  const [correctionScore, setCorrectionScore] = useState('')

  async function review(action: string) {
    const r = await run(
      () =>
        api.post(`/api/recheck/applications/${app.application_id}/issues/${issue.issue_id}/review`, {
          action,
          note: note || `${action} 核查记录`,
          boundary_note: boundary || null,
          evidence_note: action === 'EVIDENCE_PENDING' ? '请补充材料定位说明' : null,
        }),
      `争点 ${issue.issue_key} 已更新为 ${action}`,
    )
    if (r) {
      setNote('')
      setBoundary('')
      onChanged()
    }
  }

  async function requestCorrection(simulation: boolean) {
    const r = await run(
      () =>
        api.post(`/api/recheck/applications/${app.application_id}/issues/${issue.issue_id}/correction`, {
          new_score: correctionScore || null,
          reason: note || '复核确认差错，发起成绩更正',
          is_simulation: simulation,
        }),
      simulation ? '模拟更正已登记（不会进入正式成绩）' : '成绩更正已提交，等待批准岗批准',
    )
    if (r) onChanged()
  }

  return (
    <div className="score-item" style={{ marginBottom: 10 }}>
      <div className="row" style={{ justifyContent: 'space-between' }}>
        <div>
          <b>{issue.issue_key}</b> <Badge tone="blue">{issue.issue_type_label}</Badge>
          <span className="small muted"> {issue.page_no ? `第${issue.page_no}页` : ''} {issue.point_key ? `/ ${issue.point_key}` : ''}</span>
        </div>
        <Badge tone={issue.status === 'UPHELD' ? 'green' : issue.status === 'REJECTED' ? 'red' : 'amber'}>{issue.status_label}</Badge>
      </div>
      <div className="small" style={{ marginTop: 4 }}>{issue.detail}</div>
      {issue.supplements.length > 0 && (
        <div className="small-note">考生补充 {issue.supplements.length} 次：{issue.supplements.at(-1)?.content}</div>
      )}
      {issue.review_note && <div className="small muted">核查记录：{issue.review_note}</div>}
      {issue.boundary_note && <div className="small-note">受理边界：{issue.boundary_note}</div>}
      {issue.evidence_note && <div className="alert warn" style={{ marginTop: 4 }}>待补证要求：{issue.evidence_note}</div>}

      {!isOfficer && (app.status === 'APPROVED' || app.status === 'ANSWERED') && (
        <div style={{ marginTop: 6 }}>
          <textarea className="textarea" placeholder="核查说明（必填）" value={note} onChange={(e) => setNote(e.target.value)} />
          <input className="textarea" placeholder="主观分歧受理边界说明（驳回时建议填写）" value={boundary} onChange={(e) => setBoundary(e.target.value)} />
          <div className="row" style={{ marginTop: 6, gap: 6, flexWrap: 'wrap' }}>
            <button className="btn small primary" disabled={busy} onClick={() => review('UPHELD')}>异议成立</button>
            <button className="btn small" disabled={busy} onClick={() => review('REJECTED')}>异议不成立</button>
            <button className="btn small" disabled={busy} onClick={() => review('EVIDENCE_PENDING')}>要求补证</button>
            <button className="btn small" disabled={busy} onClick={() => review('UNDER_REVIEW')}>继续核查</button>
          </div>
          {issue.status === 'UPHELD' && issue.issue_type !== 'MATERIAL_OWNERSHIP' && (
            <div className="row" style={{ marginTop: 6, gap: 6, flexWrap: 'wrap' }}>
              <input className="textarea" style={{ width: 140 }} placeholder="更正后分数" value={correctionScore} onChange={(e) => setCorrectionScore(e.target.value)} />
              <button className="btn small" disabled={busy} onClick={() => requestCorrection(false)}>发起成绩更正</button>
              <button className="btn small" disabled={busy} onClick={() => requestCorrection(true)}>登记模拟更正</button>
            </div>
          )}
        </div>
      )}
    </div>
  )
}

function ReplyComposer({ app, onChanged }: { app: RecheckApplication; onChanged: () => void }) {
  const { busy, run } = useAsyncAction()
  const [summary, setSummary] = useState('')
  const [map, setMap] = useState<Record<number, string>>({})
  const allConcluded = app.issues.every((i) => ['UPHELD', 'REJECTED', 'SUPERSEDED'].includes(i.status))

  async function issue() {
    const r = await run(
      () =>
        api.post(`/api/recheck/applications/${app.application_id}/replies`, {
          summary,
          issue_items: app.issues.map((i) => ({ issue_id: i.issue_id, conclusion: map[i.issue_id] ?? '按适用规则核对后的结论' })),
        }),
      `正式答复 v 已发出`,
    )
    if (r) onChanged()
  }

  return (
    <Card title="出具正式答复" hint="必须逐项覆盖全部争点；有待补证争点时不能发出">
      {!allConcluded && <div className="alert warn">仍有争点未结论，正式答复暂不可发。</div>}
      <textarea className="textarea" placeholder="答复总述" value={summary} onChange={(e) => setSummary(e.target.value)} />
      {app.issues.map((i) => (
        <div key={i.issue_id} className="field">
          <label className="small">{i.issue_key} 逐项结论</label>
          <input className="textarea" value={map[i.issue_id] ?? ''} onChange={(e) => setMap((m) => ({ ...m, [i.issue_id]: e.target.value }))} />
        </div>
      ))}
      <button className="btn primary" disabled={busy || !allConcluded || summary.length < 5} onClick={issue}>发出正式答复</button>
    </Card>
  )
}

function CorrectionDecisions({ app, onChanged }: { app: RecheckApplication; onChanged: () => void }) {
  const { busy, run } = useAsyncAction()
  const corrections = app.corrections ?? []
  if (corrections.length === 0) return null
  return (
    <div style={{ marginTop: 12 }}>
      <h3>成绩更正批准</h3>
      {corrections.map((c) => (
        <div key={c.correction_id} className="score-item">
          <div className="row" style={{ justifyContent: 'space-between' }}>
            <span>
              更正单 #{c.correction_id} {c.point_key ? `· ${c.point_key}` : ''} {c.old_score} → {c.new_score ?? '（仅说明）'}
              {c.is_simulation && <Badge tone="amber">模拟件</Badge>}
            </span>
            <Badge tone={c.status === 'APPROVED' ? 'green' : c.status === 'REJECTED' ? 'red' : 'amber'}>{c.status_label}</Badge>
          </div>
          <div className="small muted">{c.reason}</div>
          {c.status === 'PENDING' && (
            <div className="row" style={{ marginTop: 6, gap: 8 }}>
              <button
                className="btn small primary"
                disabled={busy}
                onClick={async () => {
                  const r = await run(
                    () => api.post(`/api/recheck/corrections/${c.correction_id}/decision`, { approve: true, note: '差错属实，批准更正并重新发布' }),
                    c.is_simulation ? '模拟件被系统拦截' : '更正已批准，正式成绩已更新',
                  )
                  if (r) onChanged()
                }}
              >
                批准生效
              </button>
              <button
                className="btn small"
                disabled={busy}
                onClick={async () => {
                  const r = await run(() => api.post(`/api/recheck/corrections/${c.correction_id}/decision`, { approve: false, note: '更正依据不足，不予批准' }), '已拒绝该更正')
                  if (r) onChanged()
                }}
              >
                拒绝
              </button>
              {c.is_simulation && <span className="small-note">模拟复核更正不得进入正式成绩，批准会被系统拒绝。</span>}
            </div>
          )}
        </div>
      ))}
    </div>
  )
}

function ProxyPanel({ app, onChanged }: { app: RecheckApplication; onChanged: () => void }) {
  const { busy, run } = useAsyncAction()
  const [agentId, setAgentId] = useState('')
  const [hours, setHours] = useState(2)
  return (
    <div style={{ marginTop: 12 }}>
      <h3>代理人授权</h3>
      {(app.proxy_grants ?? []).map((g) => (
        <div key={g.grant_id} className="small" style={{ marginBottom: 4 }}>
          代理人用户 #{g.agent_user_id} · 到期 {g.expires_at ? new Date(g.expires_at).toLocaleString() : '—'}
          {g.revoked_at ? `（已撤销：${g.revoke_reason}）` : ''}
          {!g.revoked_at && (
            <button
              className="btn small"
              style={{ marginLeft: 8 }}
              disabled={busy}
              onClick={async () => {
                const r = await run(() => api.post(`/api/recheck/proxy-grants/${g.grant_id}/revoke`, { reason: '工作人员撤销代理人授权' }), '授权已撤销')
                if (r) onChanged()
              }}
            >
              撤销
            </button>
          )}
        </div>
      ))}
      <div className="row" style={{ gap: 8, flexWrap: 'wrap' }}>
        <input className="textarea" style={{ width: 160 }} placeholder="代理人用户 ID" value={agentId} onChange={(e) => setAgentId(e.target.value)} />
        <input className="textarea" style={{ width: 120 }} type="number" min={1} placeholder="有效小时数" value={hours} onChange={(e) => setHours(Number(e.target.value))} />
        <button
          className="btn small primary"
          disabled={busy || !agentId}
          onClick={async () => {
            const expiresAt = new Date(Date.now() + hours * 3600_000).toISOString()
            const r = await run(
              () => api.post(`/api/recheck/applications/${app.application_id}/proxy-grant`, { agent_user_id: Number(agentId), expires_at: expiresAt }),
              '代理人授权已登记',
            )
            if (r) onChanged()
          }}
        >
          授予授权
        </button>
      </div>
    </div>
  )
}

function RuleVersionPanel({ app, onChanged }: { app: RecheckApplication; onChanged: () => void }) {
  const { busy, run } = useAsyncAction()
  const [reason, setReason] = useState('')
  return (
    <div style={{ marginTop: 12 }}>
      <h3>遮蔽/受理规则版本</h3>
      <div className="small muted" style={{ marginBottom: 6 }}>
        当前规则版本 v{app.rule_version}。规则更新后旧派生件立即停止新下载，已完成的合法交付记录保留，在线会话只能取当前批准页。
      </div>
      <div className="row" style={{ gap: 8, flexWrap: 'wrap' }}>
        <input
          className="textarea"
          style={{ flex: 1, minWidth: 240 }}
          placeholder="规则更新原因"
          value={reason}
          onChange={(e) => setReason(e.target.value)}
        />
        <button
          className="btn small primary"
          disabled={busy || reason.length < 3}
          onClick={async () => {
            const r = await run(
              () => api.post(`/api/recheck/applications/${app.application_id}/rule-version`, { reason }),
              '规则版本已升级，旧派生件停止新下载',
            )
            if (r) {
              setReason('')
              onChanged()
            }
          }}
        >
          升级规则版本
        </button>
      </div>
    </div>
  )
}

function ErratumPanel({ app, onChanged }: { app: RecheckApplication; onChanged: () => void }) {
  const { busy, run } = useAsyncAction()
  const [pageNo, setPageNo] = useState(1)
  const [desc, setDesc] = useState('')
  return (
    <div style={{ marginTop: 12 }}>
      <h3>勘误（静态材料发布后确认差错）</h3>
      {(app.errata ?? []).map((e) => (
        <div key={e.erratum_id} className="score-item">
          <div className="small">
            第{e.page_no}页：{e.description}（源版本 {e.old_source_version} → {e.new_source_version} · {e.status_label}）
          </div>
          <div className="small-note">已通知交付记录：{e.notified_delivery_ids.length} 条；旧副本不宣称消失，在线入口只提供更正版本。</div>
          {e.status === 'PENDING' && (
            <button
              className="btn small primary"
              disabled={busy}
              onClick={async () => {
                const r = await run(() => api.post(`/api/recheck/errata/${e.erratum_id}/notify`), '已通知全部旧版本取件者')
                if (r) onChanged()
              }}
            >
              通知已取件者
            </button>
          )}
        </div>
      ))}
      <div className="row" style={{ gap: 8, flexWrap: 'wrap' }}>
        <input className="textarea" style={{ width: 110 }} type="number" min={1} value={pageNo} onChange={(e) => setPageNo(Number(e.target.value))} />
        <input className="textarea" style={{ flex: 1, minWidth: 220 }} placeholder="勘误说明" value={desc} onChange={(e) => setDesc(e.target.value)} />
        <button
          className="btn small primary"
          disabled={busy || desc.length < 5}
          onClick={async () => {
            const r = await run(
              () => api.post(`/api/recheck/applications/${app.application_id}/errata`, { page_no: pageNo, description: desc }),
              '勘误已建立，旧派生件立即过期',
            )
            if (r) {
              setDesc('')
              onChanged()
            }
          }}
        >
          建立勘误
        </button>
      </div>
    </div>
  )
}
