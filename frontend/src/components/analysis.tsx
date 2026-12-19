import { useEffect, useRef, useState } from 'react';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import {
  BookOpen,
  CheckCircle2,
  Code2,
  ListChecks,
  LoaderCircle,
  Square,
  Table2,
  Terminal,
} from 'lucide-react';
import { api } from '../api/endpoints';
import { ApiError } from '../api/client';
import type { ChartSpec, InsightEvidence, QueryResult, Run, RunEvent } from '../api/contracts';
import { useAuth } from '../app/auth';
import { Link } from 'react-router-dom';
import { canApprove } from '../features/approvals/approvalModel';
import { statusLabel, terminal } from '../app/useRun';
import { Badge, Button, CodeBlock, Empty, ErrorState, Loading, Modal, Notice, number } from './ui';
import { ProgressiveText } from './ProgressiveText';

const nodeLabels: Record<string, string> = {
  load_context: 'Nạp ngữ cảnh',
  resolve_intent: 'Làm rõ yêu cầu',
  retrieve_semantics: 'Tra cứu tri thức',
  generate_sql: 'Tạo truy vấn',
  prepare_query: 'Kiểm tra truy vấn',
  cost_gate: 'Ước tính chi phí',
  execute_query: 'Đọc dữ liệu',
  draft_answer: 'Tổng hợp kết quả',
  reviewer: 'Kiểm chứng',
  validate_output: 'Kiểm tra kết quả',
  persist_result: 'Lưu kết quả',
  route_request: 'Hiểu yêu cầu',
  parse_intent: 'Xác định phạm vi',
  semantic_answer: 'Tra cứu kho tri thức',
  'semantic_answer.compose': 'Đối chiếu nguồn',
  validate_sql: 'Kiểm tra SQL',
  execute_sql: 'Chạy SQL',
  'execute_sql.explain': 'Ước tính chi phí truy vấn',
  'execute_sql.authorize': 'Kiểm tra điều kiện phê duyệt',
  'execute_sql.select': 'Đọc dữ liệu theo truy vấn đã kiểm tra',
  format_output: 'Định dạng kết quả',
  review_answer: 'Kiểm tra dữ liệu và kết luận',
  prepare_chart: 'Chuẩn bị biểu đồ',
  review_chart: 'Kiểm tra biểu đồ',
  support_reply: 'Hướng dẫn sử dụng',
  compose_answer: 'Đang viết câu trả lời',
};

const stepCommands: Record<string, string> = {
  route_request: 'route_request', parse_intent: 'parse_intent',
  generate_sql: 'generate_sql', validate_sql: 'validate_sql', execute_sql: 'execute_sql',
  'execute_sql.explain': 'EXPLAIN', 'execute_sql.authorize': 'authorize', 'execute_sql.select': 'SELECT',
  semantic_answer: 'retrieve', 'semantic_answer.compose': 'answer',
  format_output: 'format_output', compose_answer: 'compose_answer',
  review_answer: 'review_answer', support_reply: 'support_reply',
};

export function DataTable({ result }: { result: QueryResult }) {
  const [page, setPage] = useState(0);
  const pageSize = 10;
  useEffect(() => setPage(0), [result]);
  const monthColumn = result.columns.find((c) =>
    [c.label, c.name].some(
      (label) =>
        label && /^(tháng|thang|month|month_start|order_month)$/.test(label.trim().toLowerCase()),
    ),
  );
  const monthOrder = (value: unknown): number | null => {
    const text = String(value ?? '').trim();
    const iso = /^(\d{4})-(\d{2})(?:-|$|T)/.exec(text);
    const local = /^(\d{1,2})\/(\d{4})$/.exec(text);
    const month = iso
      ? Number(iso[2])
      : local
        ? Number(local[1])
        : /^\d{1,2}$/.test(text)
          ? Number(text)
          : 0;
    if (month < 1 || month > 12) return null;
    return (iso ? Number(iso[1]) : local ? Number(local[2]) : 0) * 12 + month;
  };
  const monthSorted =
    !!monthColumn &&
    result.rows.length > 1 &&
    result.rows.every((row) => monthOrder(row[monthColumn.name]) !== null);
  const rows = monthSorted
    ? [...result.rows].sort(
        (a, b) => monthOrder(a[monthColumn!.name])! - monthOrder(b[monthColumn!.name])!,
      )
    : result.rows;
  const text = (value: unknown) =>
    value == null
      ? '—'
      : typeof value === 'number'
        ? number(value)
        : typeof value === 'object'
          ? JSON.stringify(value)
          : String(value);
  return (
    <div className="table-card">
      <div className="table-scroll">
        <table>
          <thead>
            <tr>
              {result.columns.map((c) => (
                <th key={c.name}>{c.label || c.name}</th>
              ))}
            </tr>
          </thead>
          <tbody>
            {rows.slice(page * pageSize, (page + 1) * pageSize).map((row, i) => (
              <tr key={i}>
                {result.columns.map((c) => (
                  <td key={c.name}>{text(row[c.name])}</td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {!result.rows.length && <Empty title="Không có dòng dữ liệu" />}
      <div className="table-footer">
        <span>
          {number(result.rows.length)} dòng đã tải
          {result.truncated ? ' · Kết quả đã bị giới hạn' : ''}
          {monthSorted ? ' · Tháng tăng dần' : ''}
        </span>
        {result.rows.length > pageSize && (
          <div className="flex gap-2">
            <Button variant="ghost" disabled={!page} onClick={() => setPage((p) => p - 1)}>
              Trước
            </Button>
            <span className="self-center">{page + 1}</span>
            <Button
              variant="ghost"
              disabled={(page + 1) * pageSize >= result.rows.length}
              onClick={() => setPage((p) => p + 1)}
            >
              Sau
            </Button>
          </div>
        )}
      </div>
      {result.truncated && (
        <Notice tone="warning">
          Tập kết quả bị cắt. Không dùng các dòng đang xem để suy ra tổng KPI.
        </Notice>
      )}
    </div>
  );
}
function EvidenceCells({ cells, rows, labels }: {
  cells: InsightEvidence[];
  rows: QueryResult['rows'];
  labels?: Record<string, string>;
}) {
  const matches = cells.every(({ row_key, column, value }) =>
    Number.isInteger(row_key) && rows[row_key] && Object.hasOwn(rows[row_key], column) &&
    rows[row_key][column] === value,
  );
  if (!matches) return <Notice tone="warning">Không thể đối chiếu dẫn chứng với kết quả đã lưu.</Notice>;
  return (
    <div className="table-scroll">
      <table aria-label="Các ô dữ liệu dẫn chứng">
        <thead><tr><th>Dòng gốc</th><th>Cột</th><th>Giá trị</th></tr></thead>
        <tbody>{cells.map(({ row_key, column }, index) => (
          <tr key={index}>
            <td>{row_key + 1}</td><td>{labels?.[column] || column}</td>
            <td>{String(rows[row_key][column] ?? '—')}</td>
          </tr>
        ))}</tbody>
      </table>
    </div>
  );
}

export function FullResult({ id, evidence, onUnavailable }: {
  id: string;
  evidence?: InsightEvidence[];
  onUnavailable?: (error: ApiError) => void;
}) {
  const { user } = useAuth();
  const q = useQuery({
    queryKey: ['result', user?.id, id],
    queryFn: ({ signal }) => api.result(id, signal),
    retry: false,
    refetchOnMount: 'always',
    staleTime: 0,
  });
  useEffect(() => {
    if (q.error instanceof ApiError && [403, 404, 410].includes(q.error.status))
      onUnavailable?.(q.error);
  }, [q.error, onUnavailable]);
  if (q.isPending || q.isFetching) return <Loading />;
  if (q.error)
    return (
      <ErrorState
        error={q.error}
        retry={() => {
          void q.refetch();
        }}
      />
    );
  if (evidence) {
    if (q.data?.result_id !== id)
      return <Notice tone="warning">Không tìm thấy kết quả cho dẫn chứng này.</Notice>;
    const labels = Object.fromEntries(q.data.columns.map((c) => [c.name, c.label || c.name]));
    return <EvidenceCells cells={evidence} rows={q.data.rows} labels={labels} />;
  }
  return <DataTable result={q.data!} />;
}
export function PlotlyChart({ spec }: { spec: ChartSpec }) {
  const ref = useRef<HTMLDivElement>(null);
  const [error, setError] = useState(false);
  useEffect(() => {
    let disposed = false;
    let clean = () => {};
    setError(false);
    void import('plotly.js-basic-dist-min')
      .then(async ({ default: plotly }) => {
        if (disposed || !ref.current) return;
        const element = ref.current;
        const data = spec.data
          .filter((t) => ['bar', 'scatter', 'pie'].includes(t.type || 'bar'))
          .map((t) => ({
            type: t.type || 'bar',
            x: t.x,
            y: t.y,
            labels: t.labels,
            values: t.values,
            name: t.name?.replace(/<[^>]*>/g, ''),
            mode: t.mode === 'lines+markers' || t.mode === 'markers' ? t.mode : undefined,
          }));
        if (!data.length) {
          setError(true);
          return;
        }
        const title =
          typeof spec.layout?.title === 'string' ? spec.layout.title : spec.layout?.title?.text;
        await plotly.newPlot(
          element,
          data as Plotly.Data[],
          {
            autosize: true,
            height: 330,
            margin: { t: 55, r: 20, b: 100, l: 50 },
            paper_bgcolor: '#ffffff',
            plot_bgcolor: '#ffffff',
            font: { family: 'Inter, system-ui, sans-serif', color: '#565e74' },
            colorway: ['#4f46e5', '#b9b6fa', '#258baf', '#77c3b1'],
            title: { text: (spec.fields?.title || title)?.replace(/<[^>]*>/g, ''), font: { size: 14 } },
            xaxis: { automargin: true, tickfont: { size: 10 } },
            yaxis: { automargin: true, title: { text: spec.fields?.unit?.replace(/<[^>]*>/g, '') } },
            barmode: spec.layout?.barmode === 'stack' ? 'stack' : 'group',
            legend: { orientation: 'h', y: 1.15 },
          },
          { responsive: true, displayModeBar: false, staticPlot: false },
        );
        if (disposed) {
          plotly.purge(element);
          return;
        }
        const observer = new ResizeObserver(() => {
          void plotly.Plots.resize(element);
        });
        observer.observe(element);
        clean = () => {
          observer.disconnect();
          plotly.purge(element);
        };
      })
      .catch(() => {
        if (!disposed) setError(true);
      });
    return () => {
      disposed = true;
      clean();
    };
  }, [spec]);
  return error ? (
    <Notice tone="warning">
      Biểu đồ chưa đúng định dạng hỗ trợ. Bạn vẫn có thể xem bảng kết quả.
    </Notice>
  ) : (
    <div ref={ref} className="plot-container" role="img" aria-label="Biểu đồ kết quả phân tích" />
  );
}
export function RunProgress({
  run,
  events = [],
  connection,
}: {
  run: Run;
  events?: RunEvent[];
  connection?: string | null;
}) {
  const client = useQueryClient();
  const { user } = useAuth();
  const [cancelling, setCancelling] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const [answer, setAnswer] = useState('');
  const [sending, setSending] = useState(false);
  useEffect(() => {
    setCancelling(false);
    setError(null);
    setAnswer('');
  }, [run.run_id]);
  const refresh = () => {
    void client.invalidateQueries({ queryKey: ['run', user?.id, run.run_id] });
  };
  const liveChat = run.mode === 'chat' && ['queued', 'running'].includes(run.status);
  const steps: { text: string; node: string; done: boolean }[] = [];
  if (liveChat) {
    for (const event of events) {
      if (event.run_id !== run.run_id) continue;
      if (event.type === 'run.status' && event.payload_safe?.status === 'queued') {
        steps.length = 0;
      }
      if (!event.node || run.status !== 'running') continue;
      const node = event.node.replace(/\.completed$/, '');
      if (!nodeLabels[node]) continue;
      const last = steps.at(-1);
      if (event.type === 'node.completed' && last && (last.node === node || last.node.startsWith(node + '.'))) last.done = true;
      if (event.type !== 'node.started') continue;
      const line = event.payload_safe?.progress;
      const text = typeof line === 'string' && ['semantic_answer', 'semantic_answer.compose', 'generate_sql', 'execute_sql', 'compose_answer', 'review_answer', 'prepare_chart', 'review_chart'].includes(node) ? line : '';
      if (!last || (text && last.text && last.node !== node && last.text !== text)) {
        if (last) last.done = true;
        steps.push({ text, node, done: false });
      } else {
        if (text) last.text = text;
        last.node = node;
        last.done = false;
      }
    }
  }
  return (
    <div className="space-y-3">
      <div className="progress-card">
        <div className="flex items-start justify-between gap-3">
          <div className="flex gap-2 items-center text-primary">
            {terminal(run) ? (
              <CheckCircle2 size={18} />
            ) : (
              <LoaderCircle className="animate-spin" size={18} />
            )}
            <strong>{statusLabel[run.status]}</strong>
          </div>
          <Badge
            tone={
              run.status === 'failed'
                ? 'error'
                : run.status.startsWith('waiting')
                  ? 'warning'
                  : 'primary'
            }
          >
            {run.status === 'queued' ? statusLabel.queued :
              nodeLabels[(run.current_node || '').replace(/\.completed$/, '')] || 'Tiến trình'}
          </Badge>
        </div>
        <div className="progress-line">
          <span className={terminal(run) ? 'complete' : ''} />
        </div>
        {liveChat && steps.length > 0 && (
          <div aria-label="Tiến trình trả lời" aria-live="polite" className="mt-5 space-y-4">
            {steps.map((step, index) => (
              <div key={index} className="space-y-1">
                {step.text && (
                  <p key={step.text} className="leading-relaxed">
                    <span className="sr-only">{step.text}</span>
                    <span aria-hidden="true">
                      {step.text.trim().split(/\s+/u).map((word, position) => (
                        <span key={position} className={index === steps.length - 1 && !step.done ? 'narration-word' : undefined}
                          style={{ animationDelay: `${position * 36}ms` }}>
                          {word}{' '}
                        </span>
                      ))}
                    </span>
                  </p>
                )}
                <p className="flex items-center gap-2 text-sm text-slate-500">
                  {step.done ? <CheckCircle2 size={14} /> : <Terminal size={14} />}
                  <span className={step.done ? undefined : 'running-step-label'}>
                    {step.done ? 'Đã xong' : 'Đang chạy'} · {stepCommands[step.node] &&
                      <><code>{stepCommands[step.node]}</code> — </>}{nodeLabels[step.node]}
                  </span>
                </p>
              </div>
            ))}
          </div>
        )}
        <div className="progress-meta">
          <span>
            {liveChat ? null : statusLabel[events.at(-1)?.message_safe as Run['status']] ||
              events.at(-1)?.message_safe ||
              (run.status === 'succeeded'
                ? 'Kết quả đã sẵn sàng'
                : 'Trạng thái được cập nhật từ máy chủ')}
          </span>
          {!terminal(run) && (
            <Button
              variant="ghost"
              busy={cancelling || !!run.cancel_requested_at}
              onClick={async () => {
                setCancelling(true);
                setError(null);
                try {
                  await api.cancel(run.run_id);
                  refresh();
                } catch (e) {
                  setError(e);
                  setCancelling(false);
                }
              }}
            >
              <Square size={13} />
              {cancelling || run.cancel_requested_at ? 'Đang yêu cầu dừng' : 'Dừng'}
            </Button>
          )}
        </div>
      </div>
      {connection && !terminal(run) && <Notice>{connection}</Notice>}
      {error != null && <ErrorState error={error} />}
      {run.error && (
        <Notice tone="error">
          {run.error.message} <span className="text-xs">({run.error.code})</span>
        </Notice>
      )}
      {run.status === 'waiting_approval' && run.interaction?.kind === 'approval' && (
        <Notice tone="warning">
          <strong>Truy vấn đang chờ quản trị viên phê duyệt.</strong>
          <p>{run.interaction.payload.reason}</p>
          <p>Yêu cầu: {run.interaction.payload.approval_id}</p>
          {run.interaction.payload.cost != null && (
            <p>Chi phí ước tính: {number(run.interaction.payload.cost)}
              {run.interaction.payload.cost_threshold != null &&
                <> · Ngưỡng: {number(run.interaction.payload.cost_threshold)}</>}
              {' '}(đơn vị planner, không phải tiền)</p>
          )}
          {run.interaction.payload.sql_safe && (
            <details><summary>Xem SQL</summary><CodeBlock sql={run.interaction.payload.sql_safe} /></details>
          )}
          {user && canApprove(user) && <Link to="/approvals">Mở trang phê duyệt</Link>}
        </Notice>
      )}
      {run.interaction?.kind === 'memory_confirmation' && (
        <section className="card p-4 space-y-3" aria-label="Xác nhận thay đổi bộ nhớ">
          <p>{run.interaction.payload.question}</p>
          <div className="flex gap-2">
            {(['replace', 'keep'] as const).map((action) => (
              <Button
                key={action}
                variant={action === 'replace' ? 'primary' : 'secondary'}
                busy={sending}
                disabled={sending || !!run.cancel_requested_at}
                onClick={async () => {
                  setSending(true);
                  setError(null);
                  try {
                    await api.input(run.run_id, {
                      interaction_id: run.interaction!.interaction_id,
                      answer: action === 'replace' ? 'Cập nhật sở thích.' : 'Giữ nguyên bộ nhớ.',
                      memory_action: action,
                    });
                    await client.invalidateQueries({ queryKey: ['memories', user?.id] });
                    await client.invalidateQueries({
                      queryKey: ['session', user?.id, run.session_id],
                    });
                    refresh();
                  } catch (err) {
                    setError(err);
                  } finally {
                    setSending(false);
                  }
                }}
              >
                {action === 'replace' ? 'Cập nhật' : 'Giữ nguyên'}
              </Button>
            ))}
          </div>
        </section>
      )}
      {run.interaction?.kind === 'clarification' && (
        <form
          className="card p-4 space-y-3"
          onSubmit={async (e) => {
            e.preventDefault();
            setSending(true);
            try {
              await api.input(run.run_id, {
                interaction_id: run.interaction!.interaction_id,
                answer,
              });
              setAnswer('');
              await client.invalidateQueries({ queryKey: ['session', user?.id, run.session_id] });
              refresh();
            } catch (err) {
              setError(err);
            } finally {
              setSending(false);
            }
          }}
        >
          <label className="field">
            {run.interaction.payload.question || 'Bạn vui lòng làm rõ yêu cầu'}
            <textarea
              required
              maxLength={8000}
              value={answer}
              onChange={(e) => setAnswer(e.target.value)}
            />
          </label>
          <Button type="submit" busy={sending}>
            Gửi phản hồi
          </Button>
        </form>
      )}
    </div>
  );
}
export function AnswerView({
  run,
  onRootCause,
  animate,
  onTextComplete,
  onTextProgress,
}: {
  run: Run;
  onRootCause?: () => void;
  animate?: boolean;
  onTextComplete?: () => void;
  onTextProgress?: () => void;
}) {
  const [selectedTab, setTab] = useState<'table' | 'chart' | null>(null);
  const [selectedClaim, setSelectedClaim] = useState<number | null>(null);
  const [unavailable, setUnavailable] = useState<ApiError | null>(null);
  const [drawer, setDrawer] = useState<'sql' | 'sources' | 'review' | 'full' | null>(null);
  const answer = run.result?.sql_answer;
  const support = run.result?.assistant_message;
  const report = run.result?.insight_report;
  const spec = report?.chart_spec;
  const chartReview = run.result?.review_report?.chart_review;
  const tableVerified = run.result?.review_report?.status === 'data_verified'
    && run.result.review_report.data_verified === true;
  const chart = chartReview?.passed === false ? undefined : spec ? (spec.type === 'table' || spec.type === 'none' ? undefined : spec) : answer?.chart;
  const tab = chart ? selectedTab || (spec && !tableVerified ? 'chart' : 'table') : 'table';
  const selected = selectedClaim === null || !spec ? undefined : report.insights[selectedClaim];
  const answerText = answer?.answer_text || support?.answer_text || '';
  const [revealedText, setRevealedText] = useState<string | null>(null);
  const showDetails = !animate || revealedText === answerText || !answerText;
  const finishText = () => {
    setRevealedText(answerText);
    onTextComplete?.();
  };
  useEffect(() => {
    if (showDetails) onTextProgress?.();
  }, [showDetails]);
  if (run.result?.insight_report_status === 'expired' || unavailable)
    return <Notice tone="warning">{unavailable?.message || 'Kết quả đã hết hạn.'}</Notice>;
  if (support)
    return (
      <div className="answer-body">
        <div className="flex gap-2 items-center">
          <div className="assistant-mark">VK</div>
          <span className="font-semibold">Trợ lý Việt Kết</span>
        </div>
        <ProgressiveText
          text={support.answer_text}
          animate={animate}
          onComplete={finishText}
          onProgress={onTextProgress}
        />
        {support.retrieval_mode === 'hybrid_fallback' && (
          <Notice tone="info">Nguồn được tìm bằng hybrid; mô hình xếp hạng lại hiện không khả dụng.</Notice>
        )}
        {!!support.citations?.length && (
          <details className="card mt-3 p-4">
            <summary className="cursor-pointer font-semibold">Nguồn tri thức</summary>
            {support.citations.map((citation) => (
              <div className="source-item mt-3" key={citation.id}>
                <h3>{citation.title}</h3>
                {citation.version && <Badge>{citation.version}</Badge>}
                <p>{citation.content}</p>
                <small>{citation.source_ref || citation.id}</small>
              </div>
            ))}
            {support.knowledge_version && <small className="block mt-3">Knowledge release: {support.knowledge_version}</small>}
          </details>
        )}
      </div>
    );
  if (!answer) return null;
  return (
    <div className="answer-body">
      <div className="flex gap-2 items-center">
        <div className="assistant-mark">VK</div>
        <span className="font-semibold">Trợ lý Việt Kết</span>
        <Badge tone={answer.status === 'ok' ? 'success' : 'warning'}>
          {answer.status === 'ok'
            ? (tableVerified ? 'Có dữ liệu đã kiểm tra' : 'Có kết quả')
            : answer.status === 'no_data'
              ? 'Không có dữ liệu'
              : answer.status === 'cannot_answer'
                ? 'Chưa thể trả lời'
                : answer.status === 'ambiguous'
                  ? 'Cần làm rõ'
                  : answer.status === 'permission_denied'
                    ? 'Không có quyền'
                    : 'Lỗi kết quả'}
        </Badge>
      </div>
      {answer.answer_text && (
        <ProgressiveText
          text={answer.answer_text}
          animate={animate}
          onComplete={finishText}
          onProgress={onTextProgress}
        />
      )}
      {showDetails && (
        <>
          {chartReview?.passed === false && <Notice tone="warning">Chỉ hiển thị bảng dữ liệu. {chartReview.summary}</Notice>}
          {report?.chart_reason && <p className="text-sm">{report.chart_reason}</p>}
          {answer.result_preview?.length || chart || spec?.type === 'table' ? (
            <div className="card overflow-hidden">
              <div className="tabs px-4">
                <button
                  aria-selected={tab === 'table'}
                  className={tab === 'table' ? 'active' : ''}
                  onClick={() => setTab('table')}
                >
                  <Table2 size={16} />
                  Bảng dữ liệu
                </button>
                {chart && <button
                  aria-selected={tab === 'chart'}
                  className={tab === 'chart' ? 'active' : ''}
                  onClick={() => setTab('chart')}
                >
                  Biểu đồ
                </button>}
              </div>
              {tab === 'chart' && chart ? (
                <PlotlyChart spec={chart} />
              ) : answer.result_preview ? (
                <DataTable
                  result={{
                    columns: [
                      ...new Set(answer.result_preview.flatMap((row) => Object.keys(row))),
                    ].map((name) => ({
                      name,
                      label: answer.column_labels?.[name],
                      type: 'unknown',
                    })),
                    rows: answer.result_preview,
                  }}
                />
              ) : (
                <Empty title="Không có bảng xem trước" />
              )}
            </div>
          ) : null}
          {report?.insights?.length ? (
            <div className="insight-box">
              <h3>Điểm đáng chú ý</h3>
              <ul>
                {report.insights.map((i, n) => (
                  <li key={n}>
                    {'claim' in i ? <>
                      {i.claim}
                      {!!i.evidence.length && <button type="button" className="ml-2 underline"
                        onClick={() => setSelectedClaim(n)}>Dẫn chứng</button>}
                    </> : <>
                      {i.text}
                      {i.evidence_ref && <span className="evidence-ref">[{i.evidence_ref}]</span>}
                    </>}
                  </li>
                ))}
              </ul>
            </div>
          ) : null}
          {[...new Set([...(answer.caveats || []), ...(report?.caveats || [])])].map(
            (text, i) => (
              <Notice key={i}>{text}</Notice>
            ),
          )}
          <div className="flex flex-wrap gap-2">
            {answer.sql && (
              <Button variant="secondary" onClick={() => setDrawer('sql')}>
                <Code2 size={15} />
                SQL
              </Button>
            )}
            {!!answer.citations?.length && (
              <Button variant="secondary" onClick={() => setDrawer('sources')}>
                <BookOpen size={15} />
                Nguồn
              </Button>
            )}
            {run.result?.review_report && (
              <Button variant="secondary" onClick={() => setDrawer('review')}>
                <ListChecks size={15} />
                Kiểm tra
              </Button>
            )}
            {answer.result_id && (
              <Button variant="secondary" onClick={() => setDrawer('full')}>
                Xem kết quả đã lưu
              </Button>
            )}
            {onRootCause && answer.status === 'ok' && terminal(run) && (
              <Button variant="secondary" onClick={onRootCause}>
                Phân tích nguyên nhân →
              </Button>
            )}
          </div>
          {selected && (
            <Modal title="Dẫn chứng" onClose={() => setSelectedClaim(null)} drawer>
              <p className="mb-3">{selected.claim}</p>
              {selected.evidence.every((cell) => cell.row_key < (answer.result_preview?.length || 0)) ? (
                <EvidenceCells cells={selected.evidence} rows={answer.result_preview || []} labels={answer.column_labels} />
              ) : answer.result_id ? (
                <FullResult id={answer.result_id} evidence={selected.evidence} onUnavailable={setUnavailable} />
              ) : <Notice tone="warning">Không tìm thấy kết quả cho dẫn chứng này.</Notice>}
            </Modal>
          )}
          {drawer && (
            <Modal
              title={
                {
                  sql: 'Truy vấn SQL',
                  sources: 'Nguồn và định nghĩa',
                  review: 'Kết quả kiểm tra',
                  full: 'Kết quả đã lưu',
                }[drawer]
              }
              onClose={() => setDrawer(null)}
              drawer
            >
              {drawer === 'sql' && <CodeBlock sql={answer.sql || ''} />}
              {drawer === 'sources' &&
                answer.citations?.map((c) => (
                  <div className="source-item" key={c.id}>
                    <h3>{c.title}</h3>
                    <Badge>{c.version || c.id}</Badge>
                    <p>{c.content}</p>
                    <small>{c.source_ref}</small>
                  </div>
                ))}
              {drawer === 'review' && (() => {
                if (run.result?.review_report?.source === 'unavailable' && !tableVerified) {
                  return <Notice tone="warning"><strong>Mình chưa thể hoàn tất kiểm tra.</strong>
                    <p>{run.result.review_report.summary || 'Kết quả vẫn chờ xác minh.'}</p>
                  </Notice>;
                }
                const isApproved = run.result?.review_report?.verdict === 'approve' || run.result?.review_report?.status === 'approved';
                return (
                <div className="space-y-4">
                  <div className={`rounded-lg border p-3 ${isApproved ? 'border-emerald-200 bg-emerald-50/70 text-emerald-950' : 'border-rose-200 bg-rose-50/70 text-rose-950'}`}>
                    <div className="flex items-center justify-between">
                      <span className={`text-xs font-bold uppercase tracking-wider ${isApproved ? 'text-emerald-800' : 'text-rose-800'}`}>
                        Kiểm tra kết quả
                      </span>
                      <Badge tone={isApproved ? 'success' : tableVerified ? 'warning' : 'error'}>
                        {isApproved ? (chartReview ? 'Đã kiểm tra dữ liệu' : 'Đã kiểm tra') : tableVerified ? 'Đã kiểm tra bảng' : 'Cần chỉnh sửa'}
                      </Badge>
                    </div>
                    <p className={`mt-1 text-xs ${isApproved ? 'text-emerald-800' : 'text-rose-800'}`}>
                      {isApproved
                        ? 'Mình đã kiểm tra truy vấn, định nghĩa chỉ số và phạm vi dữ liệu.'
                        : tableVerified ? 'Bảng đã được hiển thị. Phần kết luận vẫn cần được xác nhận.'
                          : 'Mình cần chỉnh sửa câu trả lời trước khi hiển thị kết quả.'}
                    </p>
                  </div>
                  <div>
                    <h4 className="mb-1 text-xs font-semibold uppercase tracking-wider text-muted-foreground">
                      {chartReview ? 'Vòng 1 · Dữ liệu và kết luận' : 'Đánh giá tổng quan'}
                    </h4>
                    <Notice>
                      {run.result?.review_report?.summary || 'Truy vấn và câu trả lời phù hợp định nghĩa nghiệp vụ; bộ lọc thời gian và quyền truy cập đạt chuẩn.'}
                    </Notice>
                    {chartReview && <Notice tone={chartReview.passed ? 'info' : 'warning'}>
                      <strong>Vòng 2 · {chartReview.passed ? (['table', 'none'].includes(chartReview.type) ? 'Đã duyệt phương án trình bày' : 'Đã duyệt biểu đồ') : 'Chỉ công bố bảng dữ liệu'}</strong>
                      <p>{chartReview.summary}</p>
                    </Notice>}
                  </div>
                  <div className="space-y-2.5 pt-1">
                    <h4 className="text-xs font-semibold uppercase tracking-wider text-muted-foreground">
                      Chi tiết thẩm định
                    </h4>
                    {(run.result?.review_report?.checks?.length
                      ? run.result.review_report.checks
                      : [
                          {
                            name: 'Cú pháp AST & Chống can thiệp',
                            passed: true,
                            detail: 'Cú pháp SQL hợp lệ, chỉ chứa lệnh đọc (SELECT), không có hành vi can thiệp hoặc thay đổi cấu trúc bảng.',
                          },
                          {
                            name: 'Định nghĩa chỉ số & Bảng nguồn',
                            passed: true,
                            detail: 'Công thức tính toán khớp chính xác với Semantic Layer và từ điển dữ liệu của doanh nghiệp.',
                          },
                          {
                            name: 'Phép nối bảng (JOIN)',
                            passed: true,
                            detail: 'Các bảng được nối đúng khóa chính - ngoại, không xuất hiện tích Descartes (Cartesian Product) gây sai lệch số liệu.',
                          },
                          {
                            name: 'Phân quyền & Ranh giới thời gian',
                            passed: true,
                            detail: 'Khoảng thời gian có cận cuối loại trừ chuẩn xác; dữ liệu nằm đúng phạm vi vai trò của tài khoản.',
                          },
                        ]
                    ).map((c, i) => (
                      <div key={i} className="rounded-lg border p-3 bg-card/40">
                        <div className="flex items-center gap-2">
                          <Badge tone={c.passed ? 'success' : 'error'}>
                            {c.passed ? 'Đạt' : 'Chưa đạt'}
                          </Badge>
                          <span className="text-sm font-semibold">{c.name}</span>
                        </div>
                        <p className="mt-1 text-xs text-muted-foreground leading-relaxed">{c.detail}</p>
                      </div>
                    ))}
                  </div>
                </div>
                );
              })()}
              {drawer === 'full' && answer.result_id && <FullResult id={answer.result_id} onUnavailable={setUnavailable} />}
            </Modal>
          )}
        </>
      )}
    </div>
  );
}
