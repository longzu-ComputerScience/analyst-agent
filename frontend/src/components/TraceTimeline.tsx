import { useState, type ReactNode } from 'react';
import { ChevronDown } from 'lucide-react';
import type { TraceSpan } from '../api/contracts';
import { Badge, Notice, number } from './ui';

export const statusLabel: Record<string, string> = {
  queued: 'Chờ xử lý',
  running: 'Đang chạy',
  waiting_approval: 'Chờ phê duyệt',
  waiting_input: 'Chờ bổ sung',
  succeeded: 'Hoàn tất',
  failed: 'Lỗi',
  cancelled: 'Đã hủy',
};

const stageLabel: Record<string, string> = {
  route_request: 'Định tuyến yêu cầu',
  support_reply: 'Trả lời hướng dẫn',
  semantic_answer: 'Trả lời từ tri thức',
  parse_intent: 'Phân tích câu hỏi',
  generate_sql: 'Sinh SQL',
  validate_sql: 'Kiểm tra SQL',
  execute_sql: 'Thực thi SQL',
  format_output: 'Định dạng kết quả',
  compose_answer: 'Soạn câu trả lời',
  compose_support: 'Soạn hướng dẫn',
  review_answer: 'Reviewer kiểm tra câu trả lời',
  review_chart: 'Reviewer kiểm tra biểu đồ',
  restore_query: 'Khôi phục truy vấn',
  'llm.call': 'Gọi mô hình',
  'mcp.tool_call': 'Gọi công cụ MCP',
  'uc04.context': 'Chuẩn bị ngữ cảnh hội thoại',
  'run.status': 'Đổi trạng thái lượt xử lý',
  'run.failed': 'Lượt xử lý gặp lỗi',
  'input.required': 'Yêu cầu bổ sung thông tin',
  'result.ready': 'Kết quả đã sẵn sàng',
  'approval.required': 'Cần phê duyệt',
  'approval.requested': 'Tạo yêu cầu phê duyệt',
  'approval.decided': 'Ghi nhận quyết định phê duyệt',
  'approval.cancelled': 'Hủy yêu cầu phê duyệt',
  'query.estimated': 'Ước lượng chi phí truy vấn',
  'query.started': 'Bắt đầu truy vấn',
  'query.completed': 'Truy vấn hoàn tất',
  'query.failed': 'Truy vấn gặp lỗi',
  'query.timed_out': 'Truy vấn quá thời gian',
  'query.blocked': 'Truy vấn bị chặn',
  eval_case: 'Chạy ca kiểm thử',
  finished: 'Kết thúc xử lý',
};

const toolLabel: Record<string, string> = {
  list_tables: 'Liệt kê bảng',
  describe_table: 'Đọc cấu trúc bảng',
  validate_query: 'Kiểm tra truy vấn',
  explain_query: 'Ước lượng truy vấn',
  run_query: 'Thực thi truy vấn',
};

const timestampFormat = new Intl.DateTimeFormat('vi-VN', {
  dateStyle: 'short',
  timeStyle: 'medium',
  timeZone: 'Asia/Ho_Chi_Minh',
});

function duration(ms: number) {
  return ms < 1000 ? `${number(ms)} ms` : `${number(ms / 1000)} s`;
}

function eventLabel(span: TraceSpan) {
  if (span.tool) return `MCP · ${toolLabel[span.tool] ?? span.tool}`;
  if (span.stage === 'run.status' && span.status) return statusLabel[span.status] ?? span.status;
  if (span.node) {
    const node = stageLabel[span.node] ?? span.node;
    if (span.stage === 'node.started') return `Bắt đầu · ${node}`;
    if (span.stage === 'node.completed') return `Hoàn tất · ${node}`;
    return node;
  }
  return stageLabel[span.stage] ?? span.stage;
}

function hasIssue(span: TraceSpan) {
  return (
    Boolean(span.error_code) ||
    span.policy_decision === 'deny' ||
    span.status === 'failed' ||
    [
      'run.failed',
      'query.failed',
      'query.timed_out',
      'query.blocked',
      'worker_error',
      'lease_lost',
    ].includes(span.stage)
  );
}

const filters = {
  all: { label: 'Tất cả', includes: () => true },
  issues: { label: 'Lỗi / bị chặn', includes: hasIssue },
  mcp: { label: 'MCP', includes: (span: TraceSpan) => span.stage === 'mcp.tool_call' },
  model: { label: 'Mô hình', includes: (span: TraceSpan) => span.stage === 'llm.call' },
};
type Filter = keyof typeof filters;

function technicalDetails(span: TraceSpan) {
  return JSON.stringify(
    {
      timestamp: span.timestamp,
      source: span.source,
      stage: span.stage,
      node: span.node,
      status: span.status,
      tool: span.tool,
      duration_ms: span.duration_ms,
      attempts: span.attempts,
      row_count: span.row_count,
      error_code: span.error_code,
      policy_decision: span.policy_decision,
      skill: span.skill,
      review_verdict: span.review_verdict,
      review_round: span.review_round,
      review_findings: span.review_findings,
      tokens: span.tokens && {
        input_tokens: span.tokens.input_tokens,
        output_tokens: span.tokens.output_tokens,
        total_tokens: span.tokens.total_tokens,
      },
    },
    null,
    2,
  );
}

export function TraceSummary({
  spans,
  latencyMs,
  durationHint,
  children,
}: {
  spans: readonly TraceSpan[];
  latencyMs: number | null;
  durationHint?: string;
  children: ReactNode;
}) {
  let slowest: { span: TraceSpan; position: number; durationMs: number } | undefined;
  spans.forEach((span, index) => {
    if (span.duration_ms != null && (!slowest || span.duration_ms > slowest.durationMs)) {
      slowest = { span, position: index + 1, durationMs: span.duration_ms };
    }
  });

  return (
    <div className="rounded-xl border border-indigo-100 bg-indigo-50/65 px-4 py-3.5">
      <dl className="grid gap-4 sm:grid-cols-2">
        <div>
          <dt className="text-sm text-secondary">Thời gian xử lý</dt>
          <dd className="mt-1 text-2xl font-semibold tabular-nums">
            {latencyMs == null ? '—' : duration(latencyMs)}
          </dd>
          {durationHint && <dd className="mt-0.5 text-xs text-secondary">{durationHint}</dd>}
        </div>
        {slowest && spans.length > 1 && (
          <div>
            <dt className="text-sm text-secondary">Sự kiện lâu nhất đo được</dt>
            <dd className="mt-1 text-2xl font-semibold tabular-nums">
              {duration(slowest.durationMs)}
            </dd>
            <dd className="mt-0.5 text-xs text-secondary">
              #{slowest.position} · {eventLabel(slowest.span)}
            </dd>
          </div>
        )}
      </dl>
      <div className="mt-3 flex flex-wrap items-baseline gap-x-3 gap-y-1 border-t border-indigo-100 pt-2.5 text-sm">
        {children}
      </div>
    </div>
  );
}

export function TraceTimeline({
  spans,
  truncated,
  title = 'Dòng thời gian',
  emptyContent,
}: {
  spans: readonly TraceSpan[];
  truncated?: boolean;
  title?: string;
  emptyContent?: ReactNode;
}) {
  const [filter, setFilter] = useState<Filter>('all');
  const indexed = spans.map((span, index) => ({ span, position: index + 1 }));
  const visible = indexed.filter(({ span }) => filters[filter].includes(span));
  const first = spans[0]?.timestamp;
  const origin = first ? Date.parse(first) : NaN;
  const showTime = Number.isFinite(origin);

  return (
    <section aria-label="Dòng thời gian sự kiện">
      {truncated && (
        <div className="mb-3">
          <Notice tone="warning">
            Trace vượt giới hạn lưu hoặc hiển thị. Danh sách chỉ gồm các sự kiện đã lấy được.
          </Notice>
        </div>
      )}
      <div className="flex flex-wrap items-baseline justify-between gap-x-3 gap-y-1">
        <h3 className="font-semibold">{title}</h3>
        {showTime && (
          <p className="text-xs text-secondary">
            Mốc #1 <time dateTime={first}>{timestampFormat.format(origin)}</time>
          </p>
        )}
      </div>
      {indexed.length > 0 && (
        <div role="group" aria-label="Lọc sự kiện trace" className="my-3 flex flex-wrap gap-2">
          {(Object.keys(filters) as Filter[]).map((key) => (
            <button
              key={key}
              type="button"
              aria-pressed={filter === key}
              onClick={() => setFilter(key)}
              className={`inline-flex items-center gap-2 rounded-full border px-3 py-1.5 text-xs font-semibold focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-primary ${filter === key ? 'border-primary bg-primary text-white' : 'border-slate-200 bg-white text-secondary hover:border-indigo-300'}`}
            >
              {filters[key].label}
              <span className="tabular-nums">
                {number(indexed.filter(({ span }) => filters[key].includes(span)).length)}
              </span>
            </button>
          ))}
        </div>
      )}

      {visible.length ? (
        <ol aria-label="Sự kiện theo thứ tự ghi nhận" className="list-none">
          {visible.map(({ span, position }) => {
            const issue = hasIssue(span);
            const approval =
              span.status === 'waiting_approval' ||
              ['approval.requested', 'approval.required'].includes(span.stage);
            const timestamp = span.timestamp ? Date.parse(span.timestamp) : NaN;
            return (
              <li
                value={position}
                key={position}
                className={`grid gap-3 ${showTime ? 'grid-cols-[4rem_minmax(0,1fr)] sm:grid-cols-[5rem_minmax(0,1fr)]' : 'grid-cols-[2.5rem_minmax(0,1fr)]'}`}
              >
                <div className="pt-3 text-right tabular-nums">
                  <span className="block text-xs font-semibold text-primary">#{position}</span>
                  {showTime && Number.isFinite(timestamp) && (
                    <time
                      dateTime={span.timestamp}
                      title={timestampFormat.format(timestamp)}
                      className="block text-[0.7rem] text-secondary"
                    >
                      +{duration(Math.max(0, timestamp - origin))}
                    </time>
                  )}
                </div>
                <div className="relative border-l border-slate-200 pl-4">
                  <span
                    aria-hidden="true"
                    className={`absolute top-[1.05rem] left-0 size-2.5 -translate-x-1/2 rounded-full border-2 border-white ${issue ? 'bg-error' : approval ? 'bg-amber-500' : 'bg-primary-container'}`}
                  />
                  <div className="border-b border-slate-100 py-2.5">
                    <div className="flex flex-wrap items-center justify-between gap-x-3 gap-y-1">
                      <strong className="break-words text-sm">{eventLabel(span)}</strong>
                      {span.duration_ms != null && (
                        <span className="text-xs font-medium tabular-nums text-secondary">
                          {duration(span.duration_ms)}
                        </span>
                      )}
                    </div>
                    <div className="mt-1 flex flex-wrap items-center gap-x-2 gap-y-1 text-xs text-secondary">
                      {span.tool && <code>{span.tool}</code>}
                      {issue && (
                        <Badge tone="error">
                          {span.error_code ??
                            (span.policy_decision === 'deny' || span.stage === 'query.blocked'
                              ? 'Bị chặn'
                              : 'Lỗi')}
                        </Badge>
                      )}
                      {approval && <Badge tone="warning">Phê duyệt</Badge>}
                      {span.policy_decision === 'allow' && <span>Cho phép</span>}
                      {span.policy_decision === 'allow_masked' && <span>Cho phép có che dữ liệu</span>}
                      {span.tokens && <span>{number(span.tokens.total_tokens)} token</span>}
                      {span.review_verdict && (
                        <span>
                          {span.review_verdict === 'approve'
                            ? 'Reviewer chấp nhận'
                            : 'Reviewer yêu cầu sửa'}
                        </span>
                      )}
                      {span.review_findings != null && (
                        <span>{number(span.review_findings)} phát hiện</span>
                      )}
                      <details className="group min-w-0 basis-full">
                        <summary className="inline-flex cursor-pointer list-none items-center gap-1 rounded py-0.5 font-medium text-primary hover:underline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-primary [&::-webkit-details-marker]:hidden">
                          <ChevronDown
                            size={14}
                            aria-hidden="true"
                            className="group-open:rotate-180"
                          />
                          Chi tiết kỹ thuật
                        </summary>
                        <pre
                          className="trace-block mt-1"
                          aria-label={`Metadata sự kiện số ${position}`}
                        >
                          <code>{technicalDetails(span)}</code>
                        </pre>
                      </details>
                    </div>
                  </div>
                </div>
              </li>
            );
          })}
        </ol>
      ) : indexed.length ? (
        <p className="py-4 text-sm text-secondary" role="status">
          Không có sự kiện phù hợp với bộ lọc này.
        </p>
      ) : (
        <div className="mt-3">
          {emptyContent ?? (
            <p className="text-sm text-secondary" role="status">
              Lượt xử lý chưa ghi nhận sự kiện.
            </p>
          )}
        </div>
      )}
    </section>
  );
}
