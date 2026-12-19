import { useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { FlaskConical, ShieldCheck } from 'lucide-react';
import { api } from '../../api/endpoints';
import type { EvalCase, EvalReview, EvalReviewCategory } from '../../api/contracts';
import { useAuth } from '../../app/auth';
import { IS_DEMO } from '../../api/client';
import { Link } from 'react-router-dom';
import { TraceSummary, TraceTimeline } from '../../components/TraceTimeline';

const display = (value: number | null | undefined, unit = '') => value == null ? '—' : number(value) + unit;
const percentage = (value: number | null | undefined) => value == null ? '—' : display(value * 100, '%');

import {
  Badge,
  Button,
  Empty,
  ErrorState,
  Loading,
  Modal,
  Notice,
  PageHeader,
  SearchBox,
  Stat,
  formatDate,
  number,
} from '../../components/ui';

const verdict: Record<EvalReview['expected'], string> = {
  approve: 'Chấp nhận',
  request_changes: 'Yêu cầu sửa',
};
const reviewSource: Record<EvalReview['source'], string> = {
  llm_and_rules: 'Mô hình và bộ luật',
  rules_only: 'Bộ luật Reviewer',
  unavailable: 'Reviewer không khả dụng',
};
const category: Record<EvalReviewCategory, string> = {
  join_fanout: 'Nhân dòng khi JOIN',
  missing_filter: 'Thiếu bộ lọc',
  wrong_metric: 'Sai chỉ số',
  time_range: 'Sai khoảng thời gian',
  unsupported_claim: 'Nhận định thiếu bằng chứng',
  other: 'Khác',
};

const caseLabel = (name: string) => {
  const match = name.match(/^FULL \/ ([a-z0-9_]+)$/i);
  return match ? `Toàn bộ / ${match[1].replaceAll('_', ' ')}` : name;
};
const modeLabel = (mode?: string) => mode === 'mixed' ? 'kết hợp' : mode || 'mock';

function CaseTrace({ detail }: { detail: EvalCase }) {
  const review = detail.review;
  const trace = detail.trace ?? [];
  return <>
    <TraceSummary spans={trace} latencyMs={detail.latency_ms}>
      {detail.tokens != null ? <strong>{number(detail.tokens)} token</strong> : <span className="text-xs text-secondary">Chưa ghi nhận token</span>}
      {detail.cost != null && <span className="text-xs text-secondary">Chi phí {display(detail.cost, ' VNĐ')}</span>}
    </TraceSummary>
    {review && <section className="space-y-2">
      <h3>Kết quả Reviewer đã lưu</h3>
      <dl className="grid grid-cols-2 gap-3 text-sm">
        <div><dt>Kỳ vọng</dt><dd><strong>{verdict[review.expected]}</strong></dd></div>
        <div><dt>Reviewer trả về</dt><dd><strong>{review.predicted ? verdict[review.predicted] : '—'}</strong></dd></div>
        <div><dt>Nhóm lỗi kỳ vọng</dt><dd>{review.expected_category ? category[review.expected_category] : '—'}</dd></div>
        <div><dt>Nhóm lỗi phát hiện</dt><dd>{review.observed_categories.map(c => category[c]).join(', ') || 'Không có'}</dd></div>
      </dl>
      <p className="text-sm text-secondary">{reviewSource[review.source]}</p>
    </section>}
    <TraceTimeline
      spans={trace}
      truncated={detail.trace_truncated}
      title="Dòng thời gian ca kiểm thử"
      emptyContent={detail.trace_safe ? <pre className="trace-block">{detail.trace_safe}</pre>
        : <Notice>Snapshot này chưa ghi lại các bước thực thi của ca.</Notice>}
    />
  </>;
}

export function EvaluationsPage() {
  const { user } = useAuth();
  const [selected, setSelected] = useState('');
  const [comparison, setComparison] = useState('');
  const [search, setSearch] = useState('');
  const [filter, setFilter] = useState('all');
  const [uc, setUc] = useState('all');
  const [detail, setDetail] = useState<EvalCase | null>(null);
  const runs = useQuery({
    queryKey: ['evals', user!.id],
    queryFn: ({ signal }) => api.evals(signal),
    retry: false,
  });
  const id = selected || runs.data?.[0]?.id;
  const run = useQuery({
    queryKey: ['eval', user!.id, id],
    queryFn: ({ signal }) => api.eval(id!, signal),
    enabled: !!id,
    retry: false,
  });
  const compare = useQuery({
    queryKey: ['eval', user!.id, comparison],
    queryFn: ({ signal }) => api.eval(comparison, signal),
    enabled: !!comparison && comparison !== id,
    retry: false,
  });
  const data = run.data;
  const cases = data?.cases || [];
  const filtered = cases.filter(
    (c) =>
      (filter === 'all' || (filter === 'passed' ? c.passed : !c.passed)) &&
      (uc === 'all' || c.uc === uc) &&
      `${caseLabel(c.name)} ${c.detail}`.toLowerCase().includes(search.toLowerCase()),
  );
  const baseline = compare.data;
  const comparisonValid = !!(data && baseline && (IS_DEMO || (
    data.mode === baseline.mode && data.suite === baseline.suite &&
    data.dataset_snapshot === baseline.dataset_snapshot &&
    cases.map(c => c.id).sort().join('|') === (baseline.cases || []).map(c => c.id).sort().join('|')
  )));
  const passRate = data?.pass_rate ?? (cases.length ? cases.filter(c => c.passed).length / cases.length : null);
  const baselineRate = baseline?.pass_rate ?? (baseline?.cases?.length ? baseline.cases.filter(c => c.passed).length / baseline.cases.length : null);
  const delta = comparisonValid && passRate != null && baselineRate != null ? (passRate - baselineRate) * 100 : null;
  return (
    <>
      <PageHeader
        eyebrow="ĐÁNH GIÁ HỆ THỐNG"
        title="Hiệu năng & độ chính xác"
        description="Theo dõi kết quả kiểm chứng các use case và so sánh phiên bản."
        actions={
          <div className="flex gap-2 flex-wrap"><Link className="btn" to="/observability">Giám sát Agent</Link><Badge tone="primary"><FlaskConical size={15} />{IS_DEMO ? 'Dữ liệu minh họa' : 'Snapshot kiểm chứng'}</Badge></div>
        }
      />
      <Notice>
        <div className="flex items-center gap-2 font-semibold">
          <ShieldCheck size={18} />
          Dữ liệu đánh giá độc lập
        </div>
        <p className="mt-1">
          {IS_DEMO ? 'Các số liệu dưới đây là minh họa, không phải kết quả kiểm chứng thực tế.' : 'Snapshot do bộ đánh giá độc lập công bố. Offline pass rate không phải EX (Execution Accuracy). Dấu — nghĩa là chưa đo; không hiển thị gold, SQL hay kết quả thô.'}
        </p>
      </Notice>
      {runs.isPending ? (
        <Loading />
      ) : runs.error ? (
        <ErrorState
          error={runs.error}
          retry={() => {
            void runs.refetch();
          }}
        />
      ) : !runs.data?.length ? (
        <Empty
          title="Chưa có kết quả đánh giá"
          description="Kết quả sẽ được công bố sau khi bộ đánh giá hoàn tất."
        />
      ) : (
        <>
          <div className="filter-bar my-5">
            <label className="field">
              Lần đánh giá
              <select
                value={id || ''}
                onChange={(e) => {
                  setSelected(e.target.value);
                  if (comparison === e.target.value) setComparison('');
                }}
              >
                {runs.data.map((r) => (
                  <option key={r.id} value={r.id}>
                    {r.suite || 'Demo'} · {modeLabel(r.mode)} · {r.version.slice(0, 10)} · {formatDate(r.created_at)}
                  </option>
                ))}
              </select>
            </label>
            <label className="field">
              So sánh với
              <select value={comparison} onChange={(e) => setComparison(e.target.value)}>
                <option value="">Không so sánh</option>
                {runs.data
                  .filter((r) => r.id !== id)
                  .map((r) => (
                    <option key={r.id} value={r.id}>
                      {r.suite || 'Demo'} · {modeLabel(r.mode)} · {r.version.slice(0, 10)} · {formatDate(r.created_at)}
                    </option>
                  ))}
              </select>
            </label>
          </div>
          {run.isPending ? (
            <Loading />
          ) : run.error ? (
            <ErrorState
              error={run.error}
              retry={() => {
                void run.refetch();
              }}
            />
          ) : data ? (
            <>
              {compare.error && (
                <ErrorState
                  error={compare.error}
                  retry={() => {
                    void compare.refetch();
                  }}
                />
              )}
              {baseline && !comparisonValid && <Notice>Không so sánh trực tiếp: khác suite, mode, snapshot hoặc danh sách case.</Notice>}
              <div className="stats-grid mb-5">
                <Stat label="Tỷ lệ ca đạt" value={percentage(passRate)} hint={delta == null ? 'Không đồng nghĩa với EX' : `${delta > 0 ? '+' : ''}${number(delta)} điểm % so với bản đối chiếu`} />
                <Stat
                  label="Độ chính xác thực thi (EX)"
                  value={percentage(data.execution_accuracy)}
                  hint={data.ex_verified_cases != null ? `${data.ex_verified_cases} ca EX đã đo` : 'Chỉ khi có ground truth thực thi'}
                />
                <Stat
                  label="Độ trễ P95"
                  value={display(data.latency_p95_ms, ' ms')}
                  hint={
                    comparisonValid && baseline ? `Bản đối chiếu: ${display(baseline.latency_p95_ms, ' ms')}` : data.latency_cases != null ? `${data.latency_cases} ca có số đo` : undefined
                  }
                />
                <Stat
                  label="Token trung bình"
                  value={display(data.avg_tokens)}
                  hint={
                    comparisonValid && baseline ? `Bản đối chiếu: ${display(baseline.avg_tokens)}` : data.token_cases != null ? `${data.token_cases} ca có số đo` : undefined
                  }
                />
                <Stat
                  label="Chi phí trung bình / lượt"
                  value={display(data.avg_cost, ' VNĐ')}
                  hint={
                    comparisonValid && baseline ? `Bản đối chiếu: ${display(baseline.avg_cost, ' VNĐ')}` : data.cost_cases != null ? `${data.cost_cases} ca có số đo` : undefined
                  }
                />
              </div>
              <div className="eval-overview card mb-5">
                <div>
                  <h2>Phân bố kết quả</h2>
                  <p className="text-secondary mt-1">{cases.length} ca trong lần đánh giá này</p>
                </div>
                <div
                  className="eval-bar"
                  aria-label={`${cases.filter((c) => c.passed).length} ca đạt trên ${cases.length}`}
                >
                  <span
                    style={{
                      width: `${cases.length ? (cases.filter((c) => c.passed).length / cases.length) * 100 : 0}%`,
                    }}
                  />
                </div>
                <div className="flex gap-3">
                  <Badge tone="success">{cases.filter((c) => c.passed).length} đạt</Badge>
                  <Badge tone="error">{cases.filter((c) => !c.passed).length} chưa đạt</Badge>
                </div>
              </div>
              <section className="card">
                <div className="section-heading p-5">
                  <div>
                    <h2>Danh sách ca kiểm thử</h2>
                    <p>Bằng chứng kiểm tra theo từng use case</p>
                  </div>
                  <Badge>{cases.length} ca</Badge>
                </div>
                <div className="filter-bar">
                  <SearchBox value={search} onChange={setSearch} placeholder="Tìm ca kiểm thử" />
                  <select
                    aria-label="Lọc kết quả"
                    value={filter}
                    onChange={(e) => setFilter(e.target.value)}
                  >
                    <option value="all">Tất cả kết quả</option>
                    <option value="passed">Đạt</option>
                    <option value="failed">Chưa đạt</option>
                  </select>
                  <select
                    aria-label="Lọc use case"
                    value={uc}
                    onChange={(e) => setUc(e.target.value)}
                  >
                    <option value="all">Tất cả use case</option>
                    {[...new Set(cases.map((c) => c.uc))].sort().map((u) => (
                      <option key={u}>{u}</option>
                    ))}
                  </select>
                </div>
                {filtered.length ? (
                  <div className="table-scroll">
                    <table>
                      <thead>
                        <tr>
                          <th>Ca kiểm thử</th>
                          <th>Use case</th>
                          <th>Kết quả</th>
                          <th>Độ trễ</th>
                          <th>Token</th>
                          <th>Chi tiết</th>
                        </tr>
                      </thead>
                      <tbody>
                        {filtered.map((c) => (
                          <tr key={c.id}>
                            <td>
                              <strong>{caseLabel(c.name)}</strong>
                              <small className="block mt-1 max-w-md">{c.detail}</small>
                            </td>
                            <td>
                              <Badge>{c.uc === 'FULL' ? 'Full eval' : c.uc}</Badge>
                            </td>
                            <td>
                              <Badge tone={c.passed ? 'success' : 'error'}>
                                {c.passed ? 'Đạt' : 'Chưa đạt'}
                              </Badge>
                            </td>
                            <td>{display(c.latency_ms, ' ms')}</td>
                            <td>{display(c.tokens)}</td>
                            <td>
                              <Button variant="ghost" onClick={() => setDetail(c)}>
                                Xem chi tiết
                              </Button>
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                ) : (
                  <Empty title="Không có ca phù hợp bộ lọc" />
                )}
              </section>
            </>
          ) : null}
        </>
      )}
      {detail && (
        <Modal title="Chi tiết ca kiểm thử" drawer onClose={() => setDetail(null)}>
          <div className="space-y-4">
            <Badge tone={detail.passed ? 'success' : 'error'}>
              {detail.uc === 'FULL' ? 'Full eval' : detail.uc} · {detail.passed ? 'Đạt' : 'Chưa đạt'}
            </Badge>
            <h2>{caseLabel(detail.name)}</h2>
            <p>{detail.detail}</p>
            <CaseTrace detail={detail} />
          </div>
        </Modal>
      )}
    </>
  );
}
