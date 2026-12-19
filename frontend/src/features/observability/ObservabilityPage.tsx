import { useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { Activity, RefreshCw, ShieldCheck } from 'lucide-react';
import { Link } from 'react-router-dom';
import { api } from '../../api/endpoints';
import { IS_DEMO } from '../../api/client';
import { useAuth } from '../../app/auth';
import { Badge, Button, Empty, ErrorState, Loading, Modal, Notice, PageHeader, Stat, formatDate, number } from '../../components/ui';
import type { ObservationRun } from '../../api/contracts';
import { TraceSummary, TraceTimeline, statusLabel } from '../../components/TraceTimeline';

const display = (value: number | null | undefined, unit = '') => value == null ? '—' : number(value) + unit;
const modeLabel: Record<string, string> = { chat: 'Hỏi đáp', root_cause: 'Phân tích nguyên nhân', business_report: 'Báo cáo' };
function RunStatus({ status }: { status: string }) {
  return <Badge tone={status === 'succeeded' ? 'success' : status === 'failed' ? 'error' : 'neutral'}>{statusLabel[status] || status}</Badge>;
}
function usageLabel(run: ObservationRun) {
  return run.calls ? `${run.observed_calls}/${run.calls} call có usage` : 'Chưa ghi nhận usage';
}
function TraceDetail({ id, close }: { id: string; close: () => void }) {
  const { user } = useAuth();
  const query = useQuery({
    queryKey: ['observation-run', user!.id, id],
    queryFn: ({ signal }) => api.observationRun(id, signal),
    retry: false,
  });
  const run = query.data;
  return <Modal title="Trace của lượt xử lý" drawer onClose={close}>
    {query.isPending ? <Loading /> : query.error ? <ErrorState error={query.error} retry={() => void query.refetch()} /> : run && <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex flex-wrap items-center gap-2">
          <RunStatus status={run.status} />
          <Badge>{modeLabel[run.mode] ?? run.mode}</Badge>
          {run.actor_name && <span className="text-xs text-secondary">{run.actor_name}</span>}
          {run.actor_id && <code aria-label="User ID" className="text-xs text-secondary">({run.actor_id})</code>}
        </div>
        <code aria-label="Run ID" className="break-all text-xs text-secondary">{run.id}</code>
      </div>
      {run.session_title && <p className="text-sm font-medium">{run.session_title}</p>}
      <TraceSummary spans={run.timeline} latencyMs={run.latency_ms} durationHint="Từ lúc bắt đầu đến lúc kết thúc">
        {run.tokens ? <>
          <strong>{number(run.tokens.total_tokens)} token</strong>
          <span className="text-xs text-secondary">Đầu vào {number(run.tokens.input_tokens)} · Đầu ra {number(run.tokens.output_tokens)}</span>
          <span className="text-xs text-secondary">{run.observed_calls}/{run.calls} lượt gọi có số đo</span>
        </> : <span className="text-xs text-secondary">{run.calls ? `0/${run.calls} lượt gọi có số đo token` : 'Chưa ghi nhận token'}</span>}
      </TraceSummary>
      <TraceTimeline spans={run.timeline} truncated={run.truncated} />
    </div>}
  </Modal>;
}
export function ObservabilityPage() {
  const { user } = useAuth();
  const [hours, setHours] = useState(24);
  const [selected, setSelected] = useState<string | null>(null);
  const [status, setStatus] = useState('all');
  const [search, setSearch] = useState('');
  const query = useQuery({
    queryKey: ['observability', user!.id, hours],
    queryFn: ({ signal }) => api.observability(hours, signal),
    enabled: !IS_DEMO,
    refetchInterval: 15000,
    retry: false,
  });
  const data = query.data;
  const errors = data?.tool_errors || [];
  const maxErrors = errors.length ? errors[0].errors : 0;
  const term = search.trim().toLowerCase();
  const runs = (data?.runs || []).filter(
    r =>
      (status === 'all' || r.status === status) &&
      (!term ||
        r.id.toLowerCase().includes(term) ||
        (r.session_title || '').toLowerCase().includes(term) ||
        (r.actor_name || '').toLowerCase().includes(term) ||
        (r.actor_id || '').toLowerCase().includes(term) ||
        (modeLabel[r.mode] || r.mode).toLowerCase().includes(term)),
  );
  return <>
    <PageHeader eyebrow="OBSERVABILITY" title="Giám sát Agent" description="Theo dõi các lượt chạy, lỗi công cụ, phê duyệt và trace an toàn." actions={<div className="flex flex-wrap gap-2"><Link className="btn" to="/evaluations">Đánh giá</Link><Button variant="ghost" onClick={() => void query.refetch()} disabled={IS_DEMO || query.isFetching}><RefreshCw size={16} /> Làm mới</Button></div>} />
    <Notice><div className="flex items-center gap-2 font-semibold"><ShieldCheck size={18} /> Metadata an toàn · chỉ quản trị viên</div><p className="mt-1">Không hiển thị câu hỏi, SQL, prompt, dữ liệu nghiệp vụ hay thông tin nhận dạng. Token chỉ gồm các structured model call có usage; chi phí là ước tính nếu đã cấu hình đơn giá, không phải hóa đơn.</p></Notice>
    {IS_DEMO ? <Empty title="Cần backend thật để xem telemetry" description="Chế độ demo không tạo dữ liệu giám sát giả." /> : <>
      <div className="filter-bar my-5"><label className="field">Khoảng thời gian<select value={hours} onChange={e => setHours(Number(e.target.value))}><option value={1}>1 giờ</option><option value={24}>24 giờ</option><option value={168}>7 ngày</option></select></label><span className="text-sm text-secondary">Tự cập nhật mỗi 15 giây</span></div>
      {query.isPending ? <Loading /> : query.error ? <ErrorState error={query.error} retry={() => void query.refetch()} /> : data && <>
        <div className="stats-grid mb-5">
          <Stat label="Tổng lượt chạy" value={number(data.total_runs)} hint={number(data.terminal_runs) + ' lượt đã kết thúc'} icon={<Activity size={19} />} />
          <Stat label="Tỷ lệ thành công" value={data.success_rate == null ? '—' : display(data.success_rate * 100, '%')} hint={`${data.succeeded_runs}/${data.terminal_runs} lượt kết thúc`} />
          <Stat label="Độ trễ P95" value={display(data.latency_p95_ms, ' ms')} hint="Từ lúc bắt đầu đến lúc kết thúc (gồm thời gian chờ)" />
          <Stat label="Quyết định bị chặn" value={number(data.blocked_decisions)} hint="Policy deny và query.blocked" />
          <Stat label="Chờ phê duyệt" value={number(data.pending_approvals)} hint={number(data.waiting_approval_runs) + ' lượt đang chờ'} />
        </div>
        <section className="card p-5 mb-5">
          <div className="section-heading"><div><h2>Công cụ có lỗi</h2><p>Đếm từ audit MCP và lỗi truy vấn logic; không cộng hai nguồn vì có thể trùng lượt.</p></div><Badge>{errors.length} nhóm</Badge></div>
          {errors.length ? <div className="space-y-3 mt-4">{errors.map(t => <div key={t.tool}><div className="flex justify-between text-sm gap-2"><span>{t.tool}</span><strong>{number(t.errors)}</strong></div><div className="h-2 rounded bg-gray-200 mt-2"><div className="h-full rounded bg-red-500" style={{width: (100 * t.errors / maxErrors) + '%'}} /></div></div>)}</div> : <p className="text-sm text-secondary mt-3">Chưa ghi nhận lỗi công cụ trong khoảng thời gian này.</p>}
        </section>
        <section className="card">
          <div className="section-heading p-5"><div><h2>Trace explorer</h2><p>Tối đa 100 lượt mới nhất · tìm theo tên phiên, người gửi hoặc run ID.</p></div><Badge>{runs.length} lượt</Badge></div>
          <div className="filter-bar">
            <input aria-label="Tìm theo tên phiên, người gửi hoặc run ID" placeholder="Tìm tên phiên, người gửi hoặc run ID" value={search} onChange={e => setSearch(e.target.value)} />
            <select aria-label="Trạng thái" value={status} onChange={e => setStatus(e.target.value)}><option value="all">Tất cả trạng thái</option>{Object.entries(statusLabel).map(([id, label]) => <option key={id} value={id}>{label}</option>)}</select>
          </div>
          {runs.length ? <div className="table-scroll"><table><thead><tr><th>Phiên / Người gửi / Run ID</th><th>Trạng thái</th><th>Độ trễ</th><th>Token ghi nhận</th><th>Chi phí ước tính</th><th>Trace</th></tr></thead><tbody>
            {runs.map(run => <tr key={run.id}><td><strong>{run.session_title || modeLabel[run.mode] || run.mode}</strong>{(run.actor_name || run.actor_id) && <small className="block mt-1">{run.actor_name}{run.actor_id && <span className="font-mono text-xs text-secondary"> ({run.actor_id})</span>}</small>}<small className="block mt-1"><span className="font-mono text-xs">{run.id}</span> · {formatDate(run.created_at)} · {modeLabel[run.mode] ?? run.mode}</small></td><td><RunStatus status={run.status} /></td><td>{display(run.latency_ms, ' ms')}</td><td>{display(run.tokens?.total_tokens)}<small className="block mt-1">{usageLabel(run)}</small></td><td>{display(run.estimated_cost_vnd, ' VNĐ')}</td><td><Button variant="ghost" onClick={() => setSelected(run.id)}>Xem trace</Button></td></tr>)}
          </tbody></table></div> : <Empty title="Không có lượt chạy phù hợp" description="Tạo lượt hỏi đáp mới bằng backend thật để quan sát trace." />}
        </section>
      </>}
    </>}
    {selected && <TraceDetail id={selected} close={() => setSelected(null)} />}
  </>;
}
