import { useEffect, useRef, useState, type ReactNode } from 'react';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { Link, useParams, useSearchParams } from 'react-router-dom';
import {
  ArrowDown,
  ArrowLeft,
  ArrowUp,
  CalendarDays,
  ChartNoAxesCombined,
  Check,
  ChevronRight,
  CircleHelp,
  Code2,
  Download,
  Filter,
  GitBranch,
  Globe2,
  Layers,
  ListChecks,
  LoaderCircle,
  PieChart,
  Play,
  Plus,
  RefreshCw,
  ShieldCheck,
  Timer,
  Trash2,
} from 'lucide-react';
import { api } from '../../api/endpoints';
import type { PlanStep } from '../../api/contracts';
import { newKey } from '../../api/client';
import { downloadHtml } from '../../api/reports';
import { scopeLabel, useAuth } from '../../app/auth';
import { statusLabel, terminal, useRun } from '../../app/useRun';
import { DataTable, FullResult, RunProgress } from '../../components/analysis';
import {
  Badge,
  Button,
  CodeBlock,
  Empty,
  ErrorState,
  Loading,
  Modal,
  Notice,
  formatDate,
} from '../../components/ui';
import { ContributionTable } from './ContributionTable';
import {
  analysisLimits,
  dimensionLabel,
  formatValue,
  rootCauseReport,
  stepLabels,
  stepState,
  validateDimensions,
  verification,
} from './rootCauseModel';
import './root-cause.css';

function Metric({
  label,
  value,
  hint,
  icon,
  tone = '',
}: {
  label: string;
  value: ReactNode;
  hint: string;
  icon: ReactNode;
  tone?: string;
}) {
  return (
    <div className={`rc-metric ${tone}`}>
      <div>
        <p>{label}</p>
        <strong>{value}</strong>
        <small>{hint}</small>
      </div>
      <span className="rc-metric-icon" aria-hidden="true">
        {icon}
      </span>
    </div>
  );
}

export function RootCausePage() {
  const { user } = useAuth();
  const { sessionId } = useParams();
  const [params, setParams] = useSearchParams();
  const client = useQueryClient();
  const sourceId = params.get('sourceRun');
  const id = params.get('run');
  const source = useRun(sourceId);
  const run = useRun(id);
  const session = useQuery({
    queryKey: ['session', user!.id, sessionId],
    queryFn: ({ signal }) => api.session(sessionId!, signal),
    enabled: !!sessionId,
    retry: false,
  });
  const sourceRun = source.data?.session_id === sessionId ? source.data : undefined;
  const analysis =
    run.data &&
    run.data.session_id === sessionId &&
    (!run.data.mode || run.data.mode === 'root_cause')
      ? run.data
      : undefined;
  const mismatch = (!!source.data && !sourceRun) || (!!run.data && !analysis);
  const result = analysis?.result?.root_cause;
  const interaction =
    analysis?.status === 'waiting_input' && analysis.interaction?.kind === 'plan_review'
      ? analysis.interaction
      : null;
  const [question, setQuestion] = useState('');
  const [dimensions, setDimensions] = useState<string[]>([]);
  const [submittedPlan, setSubmittedPlan] = useState<{ runId: string; steps: PlanStep[] } | null>(
    null,
  );
  const [selected, setSelected] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const [detailStep, setDetailStep] = useState<PlanStep | null>(null);
  const [sqlStepId, setSqlStepId] = useState('');
  const pending = useRef(false);
  const ticket = useRef<{ body: string; key: string; sessionId: string } | null>(null);

  useEffect(() => {
    setQuestion('');
    setError(null);
    setSubmittedPlan(null);
    setDetailStep(null);
    setSqlStepId('');
    ticket.current = null;
  }, [sessionId, sourceId]);
  useEffect(() => {
    if (sourceRun)
      setQuestion(
        (value) =>
          value ||
          `Phân tích nguyên nhân biến động: ${sourceRun.question || 'chỉ số trong hội thoại'}`,
      );
  }, [sourceRun?.run_id, sourceRun?.question]);
  useEffect(() => {
    setDimensions(interaction?.payload.steps?.map((step) => step.dimension) || []);
    setSelected('');
    setDetailStep(null);
    setSqlStepId('');
  }, [id, interaction?.interaction_id]);

  const steps =
    interaction?.payload.steps ||
    result?.steps ||
    analysis?.plan ||
    (submittedPlan?.runId === id ? submittedPlan.steps : []);
  const allowed = interaction?.payload.allowed_dimensions ?? steps.map((step) => step.dimension);
  const planError = interaction ? validateDimensions(dimensions, allowed) : null;
  const completed = steps.filter((step) => stepState(step) === 'completed').length;
  const running = steps.filter((step) => stepState(step) === 'running').length;
  const selectedSql =
    steps.find((step) => step.step_id === sqlStepId && step.sql) || steps.find((step) => step.sql);
  const detail = detailStep
    ? steps.find((step) => step.step_id === detailStep.step_id) || detailStep
    : null;
  const summary = result?.contribution_summary;
  const review = analysis?.result?.review_report;
  const verified = verification(result, review);
  const caveats = [
    ...new Set([
      ...analysisLimits(result),
      ...(result?.caveats || []),
      ...(analysis?.result?.sql_answer?.caveats || []),
    ]),
  ];
  const sessionBusy =
    !!session.data?.active_run_id &&
    !(session.data.active_run_id === id && !!analysis && terminal(analysis));
  const canStart =
    !!question.trim() &&
    question.trim().length <= 8000 &&
    !!session.data &&
    !sessionBusy &&
    !mismatch &&
    (!sourceId || (!!sourceRun && terminal(sourceRun)));

  async function start() {
    if (pending.current || !canStart || !sessionId) return;
    pending.current = true;
    setBusy(true);
    setError(null);
    const body = question.trim();
    try {
      if (!ticket.current || ticket.current.body !== body || ticket.current.sessionId !== sessionId)
        ticket.current = { body, sessionId, key: newKey() };
      const created = await api.createRun(
        sessionId,
        { question: body, mode: 'root_cause' },
        ticket.current.key,
      );
      ticket.current = null;
      setSubmittedPlan(null);
      setParams({ ...(sourceId ? { sourceRun: sourceId } : {}), run: created.run_id });
      void client.invalidateQueries({ queryKey: ['session', user!.id, sessionId] });
      void client.invalidateQueries({ queryKey: ['sessions', user!.id] });
    } catch (cause) {
      setError(cause);
    } finally {
      pending.current = false;
      setBusy(false);
    }
  }

  async function resume() {
    if (pending.current || !id || !interaction || planError || mismatch) return;
    pending.current = true;
    setBusy(true);
    setError(null);
    try {
      await api.input(id, {
        interaction_id: interaction.interaction_id,
        plan_patch: { dimensions },
      });
      setSubmittedPlan({
        runId: id,
        steps: dimensions.map((dimension) => ({
          ...(steps.find((step) => step.dimension === dimension) || {
            step_id: `dimension-${dimension}`,
            dimension,
            description: `Phân tích theo ${dimensionLabel[dimension] || dimension}`,
          }),
          status: 'pending',
        })),
      });
      await client.invalidateQueries({ queryKey: ['run', user!.id, id] });
    } catch (cause) {
      setError(cause);
    } finally {
      pending.current = false;
      setBusy(false);
    }
  }

  function reorder(index: number, offset: number) {
    setDimensions((values) => {
      const next = [...values];
      [next[index], next[index + offset]] = [next[index + offset], next[index]];
      return next;
    });
  }

  function newAnalysis() {
    if (busy || (analysis && !terminal(analysis))) return;
    setQuestion(analysis?.question || question);
    setError(null);
    setSubmittedPlan(null);
    ticket.current = null;
    setParams(sourceId ? { sourceRun: sourceId } : {});
    void session.refetch();
  }

  const displaySteps = interaction
    ? dimensions.map(
        (dimension) =>
          steps.find((step) => step.dimension === dimension) || {
            step_id: `dimension-${dimension}`,
            dimension,
            status: 'pending',
            description: 'Chiều bổ sung trong danh sách được phép.',
          },
      )
    : steps;

  return (
    <div className="root-cause-page">
      <Link
        className="rc-back"
        to={`/chat/${encodeURIComponent(sessionId!)}${sourceId ? `?run=${encodeURIComponent(sourceId)}` : ''}`}
      >
        <ArrowLeft size={16} /> Về hội thoại
      </Link>
      <header className="rc-header">
        <div className="rc-heading">
          <span className="rc-heading-icon">
            <GitBranch size={25} />
          </span>
          <div>
            <div className="rc-title-row">
              <h1>Phân tích nguyên nhân</h1>
              <Badge
                tone={
                  analysis?.status === 'failed'
                    ? 'error'
                    : analysis?.status === 'succeeded'
                      ? 'success'
                      : 'primary'
                }
              >
                {analysis ? statusLabel[analysis.status] : 'Lượt phân tích mới'}
              </Badge>
            </div>
            <p>Bóc tách biến động theo từng chiều, đối chiếu đóng góp và kiểm tra bằng chứng.</p>
          </div>
        </div>
        <div className="rc-header-actions">
          <Button
            variant="secondary"
            disabled={!result || analysis?.status !== 'succeeded' || mismatch}
            onClick={() => {
              try {
                downloadHtml(
                  rootCauseReport(analysis!),
                  `root-cause-${analysis!.run_id.replace(/[^a-zA-Z0-9_-]/g, '-')}.html`,
                );
              } catch (cause) {
                setError(cause);
              }
            }}
          >
            <Download size={16} /> Xuất báo cáo nguyên nhân
          </Button>
          <Button
            disabled={!id || busy || (!!analysis && !terminal(analysis))}
            onClick={newAnalysis}
          >
            <Plus size={16} /> Tạo lượt phân tích mới
          </Button>
        </div>
      </header>
      <section className="rc-context" aria-label="Ngữ cảnh phân tích">
        <div className="rc-context-items">
          <div>
            <CalendarDays size={18} />
            <span>
              <small>Kỳ so sánh</small>
              <strong>{result?.context?.period || 'Theo câu hỏi phân tích'}</strong>
            </span>
          </div>
          <div>
            <ChartNoAxesCombined size={18} />
            <span>
              <small>Chỉ số khảo sát</small>
              <strong>{result?.context?.metric || 'Chờ xác định chỉ số'}</strong>
            </span>
          </div>
          <div>
            <Globe2 size={18} />
            <span>
              <small>Phạm vi dữ liệu</small>
              <strong>{result?.context?.scope || scopeLabel(user!.region_scope)}</strong>
            </span>
          </div>
          <div>
            <Filter size={18} />
            <span>
              <small>Quy tắc chuẩn hóa</small>
              <strong>{result?.context?.normalization || 'Theo định nghĩa chỉ số'}</strong>
            </span>
          </div>
        </div>
        <Button
          variant="ghost"
          aria-label="Làm mới trạng thái phân tích"
          disabled={run.isFetching || source.isFetching || session.isFetching}
          onClick={() => {
            void session.refetch();
            if (id) void run.refetch();
            if (sourceId) void source.refetch();
          }}
        >
          <RefreshCw size={17} />
        </Button>
      </section>
      {mismatch && (
        <Notice tone="error">
          Lượt được chọn không phải lượt phân tích nguyên nhân của hội thoại này. Hãy quay về hội
          thoại và mở lại phân tích.
        </Notice>
      )}
      {error != null && <ErrorState error={error} />}
      {!mismatch && (
        <>
          <div className="rc-metrics">
            <Metric
              label={interaction ? 'Chiều đang chọn' : 'Chiều phân tích'}
              value={interaction || displaySteps.length ? `${displaySteps.length} chiều` : '—'}
              hint={
                interaction
                  ? 'Chờ bạn xác nhận kế hoạch'
                  : steps.length
                    ? `${completed} hoàn tất · ${running} đang chạy`
                    : 'Chờ đề xuất kế hoạch'
              }
              icon={<Layers size={23} />}
            />
            <Metric
              label="Tỷ trọng đóng góp lớn nhất"
              value={summary?.largest ? `${formatValue(summary.largest.share_percent)}%` : '—'}
              hint={
                summary?.largest
                  ? `${summary.largest.label} (${formatValue(summary.largest.change, true)} ${summary.unit})`
                  : 'Chưa có số liệu đóng góp'
              }
              icon={<PieChart size={23} />}
              tone="rc-metric-primary"
            />
            <Metric
              label="Thời gian truy vấn phân rã"
              value={
                result?.query_latency_ms != null
                  ? `${formatValue(result.query_latency_ms / 1000)} giây`
                  : '—'
              }
              hint={
                result?.query_count != null
                  ? `${formatValue(result.query_count)} truy vấn · độ sâu ${formatValue(result.depth)}`
                  : 'Chờ số liệu từ kết quả phân tích'
              }
              icon={<Timer size={23} />}
            />
            <Metric
              label="Trạng thái kiểm định"
              value={verified.value}
              hint={verified.hint}
              icon={<ShieldCheck size={23} />}
              tone={verified.passed ? 'rc-metric-success' : ''}
            />
          </div>
          <section className="rc-panel" aria-labelledby="rc-plan-title">
            <div className="rc-panel-heading">
              <div>
                <h2 id="rc-plan-title">
                  <ListChecks size={21} /> Kế hoạch phân tích thực thi
                </h2>
                <p>
                  {analysis?.question ||
                    'Xác định hiện tượng cần kiểm tra, sau đó duyệt kế hoạch trước khi chạy.'}
                </p>
              </div>
              {id && (
                <Badge>{interaction ? dimensions.length : steps.length} chiều phân tích</Badge>
              )}
            </div>
            {session.error ? (
              <ErrorState
                error={session.error}
                retry={() => {
                  void session.refetch();
                }}
              />
            ) : !id ? (
              <form
                className="rc-start-form"
                onSubmit={(event) => {
                  event.preventDefault();
                  void start();
                }}
              >
                <label className="field">
                  Hiện tượng cần kiểm tra
                  <textarea
                    required
                    maxLength={8000}
                    rows={3}
                    value={question}
                    disabled={busy}
                    onChange={(event) => setQuestion(event.target.value)}
                    placeholder="Ví dụ: Vì sao GMV quý 3 tăng so với quý 2?"
                  />
                </label>
                {source.error && (
                  <ErrorState
                    error={source.error}
                    retry={() => {
                      void source.refetch();
                    }}
                  />
                )}
                {sessionBusy && (
                  <Notice>
                    Hội thoại đang có lượt xử lý. Hãy chờ hoàn tất hoặc dừng lượt đó trước khi tạo
                    phân tích mới.
                  </Notice>
                )}
                <div className="rc-start-footer">
                  <p>
                    Trợ lý kiểm tra biến động và đề xuất kế hoạch để bạn thêm, bỏ hoặc sắp xếp các
                    chiều được phép.
                  </p>
                  <Button type="submit" busy={busy} disabled={!canStart}>
                    <Play size={16} /> Bắt đầu phân tích
                  </Button>
                </div>
              </form>
            ) : run.isPending ? (
              <Loading label="Đang tải kế hoạch phân tích…" />
            ) : run.error ? (
              <ErrorState
                error={run.error}
                retry={() => {
                  void run.refetch();
                }}
              />
            ) : analysis ? (
              <>
                {interaction && (
                  <Notice>
                    Kiểm tra các chiều bên dưới. Chỉ khi bạn xác nhận, hệ thống mới tiếp tục thực
                    thi kế hoạch.
                  </Notice>
                )}
                <ol className="rc-plan-list">
                  {displaySteps.map((step, index) => {
                    const state = interaction ? 'pending' : stepState(step);
                    const label = dimensionLabel[step.dimension] || step.dimension;
                    return (
                      <li key={step.step_id} className={`rc-plan-step rc-step-${state}`}>
                        <span className="rc-step-number">
                          {state === 'completed' ? (
                            <Check size={18} />
                          ) : state === 'running' ? (
                            <LoaderCircle size={18} className="animate-spin" />
                          ) : (
                            index + 1
                          )}
                        </span>
                        <div className="rc-step-text">
                          <h3>
                            Bước {index + 1}: {label}
                          </h3>
                          <p>
                            {step.description ||
                              `Phân rã biến động theo ${label.toLocaleLowerCase('vi')}.`}
                          </p>
                          {step.error_safe && <p className="rc-negative">{step.error_safe}</p>}
                        </div>
                        <div className="rc-step-actions">
                          {interaction ? (
                            <>
                              <button
                                type="button"
                                className="icon-button"
                                aria-label={`Đưa ${label} lên`}
                                disabled={!index || busy}
                                onClick={() => reorder(index, -1)}
                              >
                                <ArrowUp size={16} />
                              </button>
                              <button
                                type="button"
                                className="icon-button"
                                aria-label={`Đưa ${label} xuống`}
                                disabled={index === dimensions.length - 1 || busy}
                                onClick={() => reorder(index, 1)}
                              >
                                <ArrowDown size={16} />
                              </button>
                              <button
                                type="button"
                                className="icon-button text-error"
                                aria-label={`Bỏ ${label}`}
                                disabled={busy}
                                onClick={() =>
                                  setDimensions((values) =>
                                    values.filter((value) => value !== step.dimension),
                                  )
                                }
                              >
                                <Trash2 size={16} />
                              </button>
                            </>
                          ) : (
                            <>
                              <span className={`rc-step-status rc-status-${state}`}>
                                {stepLabels[state]}
                              </span>
                              <button
                                type="button"
                                className="icon-button"
                                aria-label={`Chi tiết bước ${index + 1}: ${label}`}
                                onClick={() => setDetailStep(step)}
                              >
                                <ChevronRight size={19} />
                              </button>
                            </>
                          )}
                        </div>
                      </li>
                    );
                  })}
                </ol>
                {!displaySteps.length && (
                  <Empty
                    title={
                      interaction
                        ? 'Chưa chọn chiều phân tích'
                        : terminal(analysis)
                          ? 'Không có kế hoạch được trả về'
                          : 'Đang xây dựng kế hoạch'
                    }
                    description={
                      interaction ? 'Thêm ít nhất một chiều được phép để tiếp tục.' : undefined
                    }
                  />
                )}
                {interaction && (
                  <div className="rc-plan-edit">
                    <div className="rc-add-dimension">
                      <select
                        aria-label="Chiều cần thêm"
                        value={selected}
                        disabled={busy}
                        onChange={(event) => setSelected(event.target.value)}
                      >
                        <option value="">Chọn chiều phân tích</option>
                        {allowed
                          .filter((dimension) => !dimensions.includes(dimension))
                          .map((dimension) => (
                            <option key={dimension} value={dimension}>
                              {dimensionLabel[dimension] || dimension}
                            </option>
                          ))}
                      </select>
                      <Button
                        variant="secondary"
                        disabled={
                          !selected ||
                          busy ||
                          !allowed.includes(selected) ||
                          dimensions.includes(selected)
                        }
                        onClick={() => {
                          if (allowed.includes(selected) && !dimensions.includes(selected))
                            setDimensions((values) => [...values, selected]);
                          setSelected('');
                        }}
                      >
                        <Plus size={16} /> Thêm chiều
                      </Button>
                    </div>
                    <Button
                      busy={busy}
                      disabled={!!planError}
                      onClick={() => {
                        void resume();
                      }}
                    >
                      <Play size={16} /> Xác nhận và thực thi
                    </Button>
                    {planError && (
                      <p className="rc-plan-error" role="status">
                        {planError}
                      </p>
                    )}
                  </div>
                )}
                <div className="rc-run-status">
                  <RunProgress run={analysis} events={run.events} connection={run.connection} />
                  {run.events.at(-1)?.timestamp && (
                    <small>Sự kiện mới nhất: {formatDate(run.events.at(-1)!.timestamp)}</small>
                  )}
                </div>
              </>
            ) : null}
          </section>
          <section className="rc-panel" aria-labelledby="rc-contribution-title">
            <div className="rc-panel-heading">
              <div>
                <h2 id="rc-contribution-title">
                  <ChartNoAxesCombined size={21} /> Bảng phân rã mức độ đóng góp
                </h2>
                <p>
                  {summary ? (
                    <>
                      Tổng biến động:{' '}
                      <strong className={summary.total_change < 0 ? 'rc-negative' : 'rc-positive'}>
                        {formatValue(summary.total_change, true)} {summary.unit}
                        {summary.total_change_percent != null
                          ? ` (${formatValue(summary.total_change_percent, true)}%)`
                          : ''}
                      </strong>
                    </>
                  ) : (
                    'So sánh từng nhóm và tỷ trọng đóng góp vào biến động chung.'
                  )}
                </p>
              </div>
              {summary && <span className="rc-unit">Đơn vị: {summary.unit}</span>}
            </div>
            {result?.contribution_rows?.length ? (
              <ContributionTable rows={result.contribution_rows} />
            ) : result?.contribution ? (
              <DataTable result={result.contribution} />
            ) : (
              <Empty
                title="Chưa có dữ liệu đóng góp"
                description="Bảng sẽ hiển thị khi hệ thống trả về kết quả phân rã."
              />
            )}
            {result?.contribution?.truncated && (
              <Notice tone="warning">
                Bảng đã được giới hạn số dòng. Không tính lại tổng đóng góp từ phần dữ liệu đang
                hiển thị.
              </Notice>
            )}
            <div className="rc-explainer">
              <CircleHelp size={18} />
              <p>
                Không cộng dồn trùng lặp cấp cha/con. Tỷ trọng đóng góp phản ánh mức biến động số
                học, chưa tự chứng minh quan hệ nhân quả.
              </p>
            </div>
          </section>
          <section className="rc-panel" aria-labelledby="rc-sql-title">
            <div className="rc-panel-heading">
              <h2 id="rc-sql-title">
                <Code2 size={21} /> SQL truy vấn đối chiếu
              </h2>
              {steps.some((step) => step.sql) && (
                <select
                  aria-label="Chọn bước để xem SQL"
                  value={selectedSql?.step_id || ''}
                  onChange={(event) => setSqlStepId(event.target.value)}
                >
                  {steps
                    .filter((step) => step.sql)
                    .map((step) => (
                      <option key={step.step_id} value={step.step_id}>
                        {dimensionLabel[step.dimension] || step.dimension}
                      </option>
                    ))}
                </select>
              )}
            </div>
            {selectedSql?.sql ? (
              <>
                <p className="rc-sql-caption">
                  {dimensionLabel[selectedSql.dimension] || selectedSql.dimension} ·{' '}
                  {stepLabels[stepState(selectedSql)]}
                </p>
                <CodeBlock sql={selectedSql.sql} />
              </>
            ) : (
              <Empty
                title="Chưa có SQL được cung cấp"
                description="Chỉ hiển thị truy vấn được server trả về cho từng bước phân tích."
              />
            )}
          </section>
          <section className="rc-panel" aria-labelledby="rc-conclusion-title">
            <div className="rc-panel-heading">
              <h2 id="rc-conclusion-title">
                <ShieldCheck size={21} /> Kết luận và giới hạn phân tích
              </h2>
            </div>
            <div className="rc-conclusions">
              <div className="rc-conclusion">
                <h3>
                  <Check size={17} /> Kết luận từ kết quả phân tích
                </h3>
                <p>
                  {result?.summary ||
                    analysis?.result?.sql_answer?.answer_text ||
                    'Chưa có kết luận. Cần hoàn tất kế hoạch và đối chiếu các bằng chứng trước khi đánh giá biến động.'}
                </p>
              </div>
              <div className="rc-limits">
                <h3>
                  <CircleHelp size={17} /> Giới hạn và phần chưa phân tích
                </h3>
                {caveats.length ? (
                  <ul>
                    {caveats.map((text, index) => (
                      <li key={index}>{text}</li>
                    ))}
                  </ul>
                ) : (
                  <p>
                    {analysis && !terminal(analysis)
                      ? 'Kết quả đang được xử lý. Các bước chưa hoàn tất chưa đủ cơ sở để kết luận.'
                      : 'Giới hạn chi tiết sẽ được trình bày cùng kết quả trả về.'}
                  </p>
                )}
              </div>
            </div>
            <div className="rc-explainer">
              <CircleHelp size={18} />
              <p>
                Phân tích giúp khoanh vùng yếu tố cần kiểm tra; kết luận nguyên nhân cần thêm bằng
                chứng độc lập và ngữ cảnh nghiệp vụ.
              </p>
            </div>
          </section>
        </>
      )}
      {detail && (
        <Modal
          title={`Chi tiết: ${dimensionLabel[detail.dimension] || detail.dimension}`}
          drawer
          onClose={() => setDetailStep(null)}
        >
          <div className="space-y-4">
            <Badge>{stepLabels[stepState(detail)]}</Badge>
            <p>{detail.description}</p>
            {detail.error_safe && <Notice tone="error">{detail.error_safe}</Notice>}
            {detail.skip_reason && <Notice>Bỏ qua: {detail.skip_reason}.</Notice>}
            {detail.sql && <CodeBlock sql={detail.sql} />}
            {detail.result_ref ? (
              <FullResult id={detail.result_ref} />
            ) : (
              <p>Chưa có kết quả đã lưu cho bước này.</p>
            )}
          </div>
        </Modal>
      )}
    </div>
  );
}
