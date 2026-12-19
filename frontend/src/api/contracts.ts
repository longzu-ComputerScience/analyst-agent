// Frontend API types and integration requirements: docs/API_INTEGRATION.md.
// Presentation fields and proposed extensions require agreement with the backend.
export type Role = 'regional_manager' | 'marketing_analyst' | 'hr_staff' | 'data_admin';
export interface DemoUser {
  id: string;
  /** Account identifier for the login form; proposed addition to GET /demo-users. */
  username?: string;
  display_name: string;
  role: Role;
  region_scope: string;
  scopes?: string[];
  enabled?: boolean;
}
/** Proposed password-login extension; see docs/LOGIN_API.md. */
export interface LoginRequest {
  username: string;
  password: string;
}
export interface LoginResponse {
  request_id: string;
  user: DemoUser;
}
export type RunStatus =
  | 'queued'
  | 'running'
  | 'waiting_approval'
  | 'waiting_input'
  | 'succeeded'
  | 'failed'
  | 'cancelled';
export type RunMode = 'chat' | 'root_cause' | 'business_report';
export interface ApiErrorBody {
  request_id?: string;
  error: { code: string; message: string; retryable: boolean };
}
export interface Session {
  session_id: string;
  title: string;
  owner_id?: string;
  created_at: string;
  updated_at?: string;
  active_run_id?: string | null;
  /** Proposed session-management extension; omitted means false. */
  pinned?: boolean;
  /** True when all runs in the session are business_report runs. */
  report_only?: boolean;
}
/** Proposed PATCH /sessions/{session_id}; at least one field is required. */
export type UpdateSession =
  | { title: string; pinned?: boolean }
  | { title?: string; pinned: boolean };
export interface Message {
  id: string;
  role: 'user' | 'assistant';
  content_safe: string;
  run_id?: string;
  created_at: string;
}
export interface SessionDetail extends Session {
  messages: Message[];
  runs?: Run[];
}
export interface Page<T> {
  items: T[];
  next_cursor?: string | null;
}
export interface Column {
  name: string;
  label?: string;
  type: string;
}
export interface QueryResult {
  result_id?: string;
  columns: Column[];
  rows: Record<string, unknown>[];
  row_count_returned?: number;
  truncated?: boolean;
  expires_at?: string;
}
export interface Citation {
  id: string;
  title: string;
  content?: string;
  version?: string;
  source_ref?: string;
}
export interface ChartSpec {
  fields?: Record<string, string>;
  data: {
    type?: string;
    x?: (string | number)[];
    y?: (number | null)[];
    labels?: string[];
    values?: number[];
    name?: string;
    mode?: string;
  }[];
  layout?: { title?: string | { text: string }; barmode?: string };
}
export interface SqlAnswer {
  column_labels?: Record<string, string>;
  status: 'ok' | 'no_data' | 'cannot_answer' | 'ambiguous' | 'permission_denied' | 'error';
  intent?: {
    metric: string | null;
    dimensions: string[];
    filters: Record<string, unknown>;
    time_range: { start: string | null; end: string | null };
    is_ambiguous: boolean;
    clarification_question: string | null;
    cannot_answer_reason: string | null;
  };
  answer_text?: string;
  sql?: string | null;
  tables_used?: string[];
  attempts?: number;
  execution_time_ms?: number;
  result_preview?: Record<string, unknown>[];
  result_id?: string;
  chart?: ChartSpec;
  citations?: Citation[];
  knowledge_version?: string | null;
  caveats?: string[];
}
export interface LegacyInsight {
  text: string;
  evidence_ref?: string;
}
export interface InsightEvidence {
  row_key: number;
  column: string;
  value: string | number | boolean | null;
}
export interface InsightReport {
  chart_spec: ChartSpec & {
    type: 'line' | 'bar' | 'pie' | 'scatter' | 'table' | 'none';
    fields: Record<string, string>;
  };
  chart_reason: string;
  insights: { claim: string; evidence: InsightEvidence[] }[];
  caveats: string[];
}
export interface ReviewReport {
  data_verified?: boolean;
  chart_review?: { passed: boolean; summary: string; type: InsightReport['chart_spec']['type'] };
  source?: 'llm_and_rules' | 'rules_only' | 'unavailable';
  verdict?: 'approve' | 'request_changes';
  status?: string;
  summary?: string;
  checks?: { name: string; passed: boolean; detail?: string }[];
}
export interface PlanStep {
  step_id: string;
  dimension: string;
  status?: string;
  description?: string;
  sql?: string;
  result_ref?: string;
  error_safe?: string;
  /** UC-05: why a step was not run (limit reached, not applicable, fixed by scope). */
  skip_reason?: string | null;
  attempts?: number;
}
export interface RootCauseResult {
  /** completed | premise_false | incomplete_period | no_change | no_data | limit_reached | failed */
  status?: string;
  summary?: string;
  causal_path?: {
    dimension: string;
    value: string;
    label: string;
    change: number;
    share_percent: number;
  }[];
  reconciliation?: {
    total_change: number;
    explained_sum: number;
    gap_percent: number;
    passed: boolean;
  } | null;
  unanalyzed?: { step_id: string; dimension: string; reason: string }[];
  steps?: PlanStep[];
  contribution?: QueryResult;
  caveats?: string[];
  depth?: number;
  query_count?: number;
  /** Optional presentation metadata supplied by the analysis service. */
  context?: {
    period?: string;
    metric?: string;
    /** Row scope the analysis actually ran on (principal scope plus question filters). */
    scope?: string;
    normalization?: string;
  };
  query_latency_ms?: number;
  contribution_rows?: ContributionRow[];
  contribution_summary?: {
    unit: string;
    total_change: number;
    total_change_percent?: number | null;
    largest?: { label: string; change: number; share_percent: number };
  };
}
export interface ContributionRow {
  label: string;
  previous: number | null;
  current: number | null;
  change: number | null;
  growth_percent: number | null;
  share_percent: number | null;
}
export interface BusinessReport {
  report_id: string;
  title?: string;
  summary?: string;
  period?: string;
  requested_scope?: string;
  period_kind?: 'week' | 'month' | 'quarter' | 'year';
  period_start?: string;
  period_end?: string;
  created_at?: string;
  created_by?: { id: string; display_name: string };
  scope?: string;
  data_cutoff?: string;
  windows?: Record<
    'current' | 'prev' | 'yoy',
    {
      start_date: string;
      end_date: string;
      query_end_date: string | null;
    } | null
  >;
  output_repairs?: number;
  kpis?: (ReportKpi | { label: string; value: string | number; change?: number | null })[];
  charts?: ChartSpec[];
  highlights?: (string | { text: string; evidence: string[]; event_refs: string[] })[];
  events?: {
    event_id: string;
    event_date: string;
    region_id: string | null;
    event_type: string;
    event_name: string;
    event_description: string;
  }[];
  caveats?: string[];
  citations?: Citation[];
}
export interface ReportKpi {
  name: string;
  label: string;
  unit: 'VND' | '%';
  value: number | null;
  prev: number | null;
  yoy: number | null;
  delta_pct: number | null;
  sql_ref: string;
}
export interface RunResult {
  assistant_message?: {
    kind: 'greeting' | 'capabilities' | 'app_help' | 'out_of_scope' | 'memory' | 'semantic_answer';
    answer_text: string;
    citations?: Citation[];
    knowledge_version?: string | null;
    retrieval_mode?: string | null;
  };
  sql_answer?: SqlAnswer;
  insight_report?:
    | InsightReport
    | {
        chart_spec?: undefined;
        chart_reason?: undefined;
        insights?: LegacyInsight[];
        caveats?: string[];
      };
  insight_report_status?: 'expired';
  review_report?: ReviewReport;
  root_cause?: RootCauseResult;
  business_report?: BusinessReport;
}
export interface Interaction {
  kind: 'approval' | 'clarification' | 'plan_review' | 'memory_confirmation';
  interaction_id: string;
  payload: {
    question?: string;
    approval_id?: string;
    sql_safe?: string;
    cost_threshold?: number;
    estimated_rows?: number;
    sql?: string;
    cost?: number;
    reason?: string;
    steps?: PlanStep[];
    allowed_dimensions?: string[];
  };
}
export interface Run {
  request_id: string;
  session_id: string;
  run_id: string;
  mode?: RunMode;
  status: RunStatus;
  question?: string;
  /** Optional original options, useful for pending report metadata. */
  options?: Record<string, unknown>;
  current_node?: string;
  plan?: PlanStep[];
  created_at?: string;
  cancel_requested_at?: string | null;
  result: RunResult | null;
  interaction: Interaction | null;
  error: { code: string; message: string; retryable?: boolean } | null;
}
export interface CreateRun {
  question: string;
  mode: RunMode;
  options?: Record<string, unknown>;
}
export interface RunEvent {
  event_id: string;
  type: string;
  run_id: string;
  timestamp?: string;
  node?: string;
  message_safe?: string;
  payload_safe?: Record<string, unknown>;
}
export interface Approval {
  approval_id: string;
  run_id: string;
  session_id?: string;
  title?: string;
  requested_by?: string;
  created_at?: string;
  status: 'pending' | 'approved' | 'rejected';
  sql_safe: string;
  reason: string;
  estimated_cost: number;
  cost_threshold?: number;
  estimated_rows?: number;
  decided_by?: string;
  decided_at?: string;
  /** Optional decision recorded by the server for the approval history. */
  decision?: Decision;
  alternatives?: {
    alternative_id: string;
    title: string;
    estimated_cost?: number;
    sql_safe?: string;
  }[];
}
export type Decision = {
  decision: 'approve' | 'reject' | 'use_alternative';
  alternative_id?: string;
  reason?: string;
};
export interface Memory {
  id: string;
  key: string;
  value_safe: string;
  version: number;
  updated_at?: string;
  expires_at: string | null;
}
export interface KnowledgeDocument {
  id: string;
  title: string;
  doc_type: 'table' | 'column' | 'metric' | 'join_rule' | 'example' | 'event' | 'other';
  content: string;
  citation_ref: string;
  aliases: string[];
  status: 'active' | 'superseded' | 'deprecated' | 'wontfix';
  version: string;
  indexed_version?: string;
  index_state?: string;
  activation_state?: string | null;
  activation_version?: number | null;
  updated_at?: string;
}
export interface KnowledgeVersion extends KnowledgeDocument {
  active: boolean;
  was_published: boolean;
  created_at: string;
  based_on_version?: number | null;
}
export interface KnowledgeHistory {
  versions: KnowledgeVersion[];
  activations: {
    actor_id: string;
    actor_name?: string | null;
    reason: string;
    active_version: number | null;
    target_version: number;
    state: string;
    created_at: string;
  }[];
}
export interface KnowledgeEvent {
  event_id: string;
  event_date: string;
  event_type: string;
  region_id: string | null;
  title: string;
  content: string;
  citation_ref: string;
  indexed: boolean;
}
export interface IndexJob {
  index_job_id: string;
  state: string;
  error_safe?: string;
}
export interface EvalCase {
  id: string;
  name: string;
  uc: string;
  passed: boolean;
  latency_ms: number | null;
  tokens: number | null;
  cost: number | null;
  detail: string;
  ex_passed?: boolean | null;
  trace_safe?: string | null;
  trace?: TraceSpan[];
  trace_truncated?: boolean;
  review?: EvalReview | null;
}
export type EvalReviewCategory = 'join_fanout' | 'missing_filter' | 'wrong_metric' | 'time_range' | 'unsupported_claim' | 'other';
export interface EvalReview {
  expected: 'approve' | 'request_changes';
  predicted: EvalReview['expected'] | null;
  source: 'llm_and_rules' | 'rules_only' | 'unavailable';
  expected_category: EvalReviewCategory | null;
  observed_categories: EvalReviewCategory[];
}
export interface EvalRun {
  id: string;
  version: string;
  created_at: string;
  execution_accuracy: number | null;
  latency_p95_ms: number | null;
  avg_tokens: number | null;
  avg_cost: number | null;
  mode?: 'offline' | 'live' | 'postgres' | 'mixed';
  suite?: string;
  dataset_snapshot?: string | null;
  case_count?: number;
  passed_count?: number;
  pass_rate?: number;
  ex_verified_cases?: number;
  latency_cases?: number;
  token_cases?: number;
  cost_cases?: number;
  cases?: EvalCase[];
}

export interface ObservationTokens { input_tokens: number; output_tokens: number; total_tokens: number; }
export interface ObservationRun {
  id: string; mode: string; status: string; created_at: string;
  started_at: string | null; finished_at: string | null; latency_ms: number | null;
  session_title?: string | null; actor_id?: string | null; actor_name?: string | null;
  calls: number; observed_calls: number; tokens: ObservationTokens | null;
  estimated_cost_vnd: number | null; truncated: boolean;
}
export interface TraceSpan {
  timestamp?: string; source?: string; stage: string; node?: string; status?: string;
  tool?: string; duration_ms?: number; error_code?: string; policy_decision?: string;
  tokens?: ObservationTokens; skill?: string; review_verdict?: string;
  attempts?: number; row_count?: number; review_round?: number; review_findings?: number;
}
export interface ObservationSpan extends TraceSpan { timestamp: string; source: string; }
export interface ObservationDetail extends ObservationRun { timeline: ObservationSpan[]; }
export interface ObservationOverview {
  window_hours: number; total_runs: number; terminal_runs: number; succeeded_runs: number;
  success_rate: number | null; latency_p95_ms: number | null; blocked_decisions: number;
  pending_approvals: number; waiting_approval_runs: number;
  tool_errors: { tool: string; errors: number }[]; runs: ObservationRun[];
}
