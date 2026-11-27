export type Role =
  | 'DISPATCHER'
  | 'REVIEWER'
  | 'ADJUDICATOR'
  | 'PUBLICATION_REVIEWER'
  | 'CANDIDATE'
  | 'RECHECK_OFFICER'
  | 'RECHECKER'

export interface SessionUser {
  id: number
  username: string
  display_name: string
  role: Role
  capabilities: string[]
}

export interface DemoAccount {
  username: string
  label?: string
  role?: string
  candidate_no?: string
}

export interface PointSpec {
  point_key: string
  title: string
  criteria: string
  max_score: string
  step: string
  estimated_minutes?: number
}

export interface PointState {
  point_key: string
  title: string
  max_score: string
  step: string
  criteria?: string
  estimated_minutes?: number
  status: string
  source: string | null
  mean_exact: string | null
  effective_score: string | null
  dispute_id: number | null
}

export interface TaskSummary {
  task_id: number
  task_no?: number
  slot: string
  mode: string
  point_key: string | null
  covered_points: string[]
  status: string
  status_label?: string
  reviewer_user_id?: number | null
  reviewer_name?: string | null
  estimated_minutes: number
  replaces_task_id?: number | null
  cancel_reason?: string | null
}

export interface ScriptRow {
  script_id: number
  script_ref: string
  subject: string
  rubric: string
  mode: string | null
  status: string
  status_label: string
  ready: boolean
  unresolved: string[]
}

export interface Estimate {
  mode: string
  mode_label: string
  task_count: number
  reviewer_slots: number
  completion_minutes: number
  per_task_minutes: number | Record<string, number>
  point_estimates: Record<string, number>
  point_titles?: Record<string, string>
  eligible_shortfalls: string[]
}

export interface ScriptDetail {
  script_id: number
  script_ref: string
  subject: string
  subject_id: number
  rubric: { id: number; name: string; diff_threshold: string; points: PointSpec[] }
  status: string
  state: { points: PointState[]; unresolved: string[]; ready: boolean }
  plan: { id: number; mode: string; estimate: Estimate } | null
  estimates: { whole: Estimate; split: Estimate } | null
  tasks: TaskSummary[]
  answer_excerpt: string
}

export interface ReviewerOption {
  user_id: number
  display_name: string
  person_id: number
  qualified_points: { subject_id: number; point_key: string }[]
  active_tasks: number
}

export interface AdjudicatorOption {
  user_id: number
  display_name: string
  role: string
  person_id: number
  qualified_points: string[]
}

export interface DisputeRow {
  dispute_id: number
  script_id: number
  script_ref: string
  point_key: string
  point_title: string | null
  status: string
  score_a: string
  score_b: string
  diff: string
  range_min: string
  range_max: string | null
  adjudicator_user_id: number | null
  created_at: string | null
}

export interface ReviewItemView extends PointSpec {
  excerpt: string
}

export interface TaskView {
  task_id: number
  status: string
  script_ref: string
  mode: string
  estimated_minutes: number
  items: ReviewItemView[]
  draft_items: { point_key: string; score: string | null; comment: string }[]
  submitted: boolean
  own_submission_status: string | null
  own_submission: { point_key: string; score: string; comment: string }[] | null
  peer_visibility: {
    point_key: string
    peer_visible: boolean
    peers: { anonymous_label: string; score: string; comment: string }[]
  }[]
  anonymous_labels: string[]
}

export interface PublicationOverviewRow {
  script_id: number
  script_ref: string
  ready: boolean
  unresolved: string[]
  publication: {
    id: number
    status: string
    exact_total: string
    published_score: number
    explanation: string
    approved_at: string | null
    invalidated_reason: string | null
  } | null
}

export interface Preview {
  script_id: number
  ready: boolean
  points?: PointState[]
  exact_total?: string
  published_score?: number
  rounding_note?: string
  snapshot_hash?: string
  unresolved?: string[]
  message?: string
}

// ---------------------------------------------------------------------------
// 成绩复核 / 受控查卷
// ---------------------------------------------------------------------------
export type RecheckIssueType = 'MISSED_SCORING' | 'SUM_ERROR' | 'MATERIAL_OWNERSHIP'

export interface RecheckIssue {
  issue_id: number
  issue_type: RecheckIssueType
  issue_type_label: string
  issue_key: string
  page_no: number | null
  point_key: string | null
  detail: string
  status: string
  status_label: string
  supplements: { at: string; content: string; evidence_ref?: string | null }[]
  evidence_required: boolean
  evidence_note: string | null
  review_note: string | null
  boundary_note: string | null
  reviewed_at: string | null
  reply_id: number | null
}

export interface MaterialPage {
  material_page_id: number
  page_no: number
  owner_kind: 'OWN' | 'MIXED'
  owner_label: string
  status: string
  status_label: string
  quarantine_reason: string | null
}

export interface Derivative {
  derivative_id: number
  page_no: number
  rule_version: number
  source_version: number
  content_hash: string
  status: string
  status_label: string
  generation_cost_units: number
  removed_markers: Record<string, string[]>
}

export interface Delivery {
  delivery_id: number
  channel: string
  channel_label: string
  page_no: number
  content_hash: string | null
  rule_version: number | null
  source_version: number | null
  created_at: string | null
}

export interface SessionView {
  view_id: number
  page_no: number
  action: string
  issue_id: number | null
  created_at: string | null
}

export interface RecheckSession {
  session_id: number
  status: string
  status_label: string
  scheduled_at: string | null
  expires_at: string | null
  identity_reverified_at: string | null
  last_activity_at: string | null
  close_reason: string | null
  closed_at: string | null
  resume_token: string | null
  views: SessionView[]
}

export interface RecheckReply {
  reply_id: number
  version_no: number
  status: string
  body: {
    summary: string
    boundary_note: string
    items: { issue_key: string; issue_type: string; status: string; conclusion: string; boundary_note: string | null }[]
  }
  issued_at: string | null
}

export interface RecheckErratum {
  erratum_id: number
  page_no: number
  description: string
  old_source_version: number
  new_source_version: number
  status: string
  status_label: string
  notified_delivery_ids: number[]
  notified_at: string | null
}

export interface ScoreCorrection {
  correction_id: number
  issue_id: number
  point_key: string | null
  old_score: string | null
  new_score: string | null
  reason: string
  is_simulation: boolean
  status: string
  status_label: string
  approval_note: string | null
  new_publication_id: number | null
}

export interface ProxyGrant {
  grant_id: number
  agent_user_id: number
  expires_at: string | null
  revoked_at: string | null
  revoke_reason: string | null
}

export interface RecheckApplication {
  application_id: number
  script_id: number
  script_ref: string
  candidate_user_id: number
  status: string
  status_label: string
  reason: string
  approved_page_nos: number[]
  rule_version: number
  reject_reason: string | null
  withdraw_reason: string | null
  approved_at: string | null
  withdrawn_at: string | null
  created_at: string | null
  issues: RecheckIssue[]
  material_pages?: MaterialPage[]
  workload?: {
    deliverable_page_count: number
    quarantined_page_count: number
    derivative_generated_count: number
    active_derivative_count: number
    generation_cost_units: number
  }
  derivatives?: Derivative[]
  deliveries?: Delivery[]
  sessions?: RecheckSession[]
  replies?: RecheckReply[]
  errata?: RecheckErratum[]
  corrections?: ScoreCorrection[]
  proxy_grants?: ProxyGrant[]
}

export interface RecheckTodo {
  applications: {
    application_id: number
    status: string
    pending_evidence_issues: string[]
    latest_reply_version: number | null
    erratum_notices: { erratum_id: number; page_no: number; description: string; new_source_version: number }[]
    downloaded_page_nos: number[]
    todo: string[]
  }[]
}

export interface SanitizedMaterialResponse {
  delivery_id: number
  channel: string
  access_kind: 'SELF' | 'PROXY'
  material: {
    script_code: string
    page_no: number
    source_version: number
    layers: {
      text_layer: { visible_text?: string }
      thumbnail: { image_text?: string }
      attachment_meta: { filename?: string }
    }
    content_hash: string
  }
  redaction_summary: Record<string, number>
  notice: string
}
