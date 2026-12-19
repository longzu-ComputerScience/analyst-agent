import { useRef, useState } from 'react';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { Link } from 'react-router-dom';
import {
  Check,
  CheckCircle2,
  ClipboardCheck,
  Clock3,
  Eye,
  RefreshCw,
  Search,
  ShieldCheck,
  X,
  XCircle,
} from 'lucide-react';
import { api } from '../../api/endpoints';
import { ApiError, newKey } from '../../api/client';
import type { Approval, Decision } from '../../api/contracts';
import { useAuth } from '../../app/auth';
import {
  Badge,
  Button,
  CodeBlock,
  Empty,
  ErrorState,
  Loading,
  Modal,
  Notice,
  Stat,
} from '../../components/ui';
import {
  ApprovalActions,
  ApprovalBody,
  ApprovalMetadata,
  ApprovalResources,
  ApprovalStatus,
  estimate,
} from './ApprovalContent';
import {
  approvalCostState,
  approvalFingerprint,
  approvalStatusLabels,
  decisionPayload,
  filterApprovals,
  type CostFilter,
} from './approvalModel';
import './approvals.css';

export function ApprovalsPage() {
  const { user } = useAuth();
  const client = useQueryClient();
  const queryKey = ['approvals', user!.id];
  const q = useQuery({
    queryKey,
    queryFn: ({ signal }) => api.approvals(signal),
    retry: false,
    refetchInterval: 15000,
  });
  const [tab, setTab] = useState<Approval['status']>('pending');
  const [search, setSearch] = useState('');
  const [cost, setCost] = useState<CostFilter>('all');
  const [sort, setSort] = useState<'newest' | 'oldest' | 'cost'>('newest');
  const [detailId, setDetailId] = useState<string | null>(null);
  const [selected, setSelected] = useState<{
    approval: Approval;
    decision: Decision['decision'];
  } | null>(null);
  const [reason, setReason] = useState('');
  const [alternative, setAlternative] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const [success, setSuccess] = useState('');
  const submitting = useRef(false);
  const ticket = useRef<{ fingerprint: string; key: string } | null>(null);
  const approvals = q.data || [];
  const counts = {
    pending: approvals.filter((item) => item.status === 'pending').length,
    approved: approvals.filter((item) => item.status === 'approved').length,
    rejected: approvals.filter((item) => item.status === 'rejected').length,
  };
  const over = approvals.filter(
    (item) => item.status === 'pending' && approvalCostState(item) === 'over',
  ).length;
  const filtered = filterApprovals(approvals, { status: tab, search, cost, sort });
  const detail = approvals.find((item) => item.approval_id === detailId);
  const current =
    selected && approvals.find((item) => item.approval_id === selected.approval.approval_id);
  const stale =
    !!selected &&
    (!current || approvalFingerprint(current) !== approvalFingerprint(selected.approval));
  const chosenAlternative = selected?.approval.alternatives?.find(
    (item) => item.alternative_id === alternative,
  );

  function confirm(approval: Approval, decision: Decision['decision'], alternativeId?: string) {
    setSelected({ approval, decision });
    setReason('');
    setAlternative(alternativeId || approval.alternatives?.[0]?.alternative_id || '');
    setError(null);
  }
  async function decide() {
    if (!selected || submitting.current || stale) return;
    submitting.current = true;
    setBusy(true);
    setError(null);
    try {
      const payload = decisionPayload(selected.approval, selected.decision, reason, alternative);
      // Re-read before sending; the server must also reject concurrent/stale decisions.
      await client.cancelQueries({ queryKey });
      const latest = await api.approvals();
      client.setQueryData(queryKey, latest);
      const approval = latest.find((item) => item.approval_id === selected.approval.approval_id);
      if (!approval || approvalFingerprint(approval) !== approvalFingerprint(selected.approval))
        throw new ApiError(
          409,
          'DECISION_CONFLICT',
          'Yêu cầu đã thay đổi hoặc đã được xử lý. Hãy đọc bản mới trước khi quyết định.',
        );
      const fingerprint = `${approvalFingerprint(approval)}:${JSON.stringify(payload)}`;
      if (!ticket.current || ticket.current.fingerprint !== fingerprint)
        ticket.current = { fingerprint, key: newKey() };
      await api.decide(approval.approval_id, payload, ticket.current.key);
      ticket.current = null;
      setSelected(null);
      setSuccess(
        payload.decision === 'reject'
          ? 'Đã gửi quyết định từ chối.'
          : payload.decision === 'use_alternative'
            ? 'Đã gửi quyết định sử dụng phương án thay thế.'
            : 'Đã gửi quyết định phê duyệt.',
      );
      await Promise.all([
        client.invalidateQueries({ queryKey }),
        client.invalidateQueries({ queryKey: ['run'] }),
        client.invalidateQueries({ queryKey: ['session'] }),
        client.invalidateQueries({ queryKey: ['sessions'] }),
      ]);
    } catch (cause) {
      setError(cause);
      void q.refetch();
    } finally {
      submitting.current = false;
      setBusy(false);
    }
  }
  function clearFilters() {
    setSearch('');
    setCost('all');
  }

  return (
    <div className="approvals-page">
      <header className="ap-header">
        <div>
          <span className="ap-eyebrow">
            <ShieldCheck size={15} /> QUẢN TRỊ AN TOÀN DỮ LIỆU
          </span>
          <h1>Hàng đợi Phê duyệt</h1>
          <p>Xem xét truy vấn vượt ngưỡng chi phí và lựa chọn phương án thực thi phù hợp.</p>
        </div>
        <div className="ap-header-actions">
          <Badge tone="warning">
            <Clock3 size={14} />{' '}
            {!q.data ? 'Chưa có dữ liệu' : `${counts.pending} yêu cầu chờ duyệt`}
          </Badge>
          <Button
            variant="secondary"
            busy={q.isFetching}
            onClick={() => {
              void q.refetch();
            }}
          >
            <RefreshCw size={16} /> Làm mới
          </Button>
        </div>
      </header>
      <div className="ap-overview">
        <Stat
          label="Yêu cầu chờ duyệt"
          value={!q.data ? '—' : counts.pending}
          icon={<ClipboardCheck size={20} />}
          hint={`${over} yêu cầu vượt ngưỡng chi phí`}
        />
        <Stat
          label="Đã phê duyệt"
          value={!q.data ? '—' : counts.approved}
          icon={<CheckCircle2 size={20} />}
          hint="Trong danh sách hiện có"
        />
        <Stat
          label="Đã từ chối"
          value={!q.data ? '—' : counts.rejected}
          icon={<XCircle size={20} />}
          hint="Trong danh sách hiện có"
        />
        <Stat
          label="Phạm vi thao tác"
          value="Chỉ đọc"
          icon={<ShieldCheck size={20} />}
          hint="Duyệt chi phí không cấp thêm quyền dữ liệu"
        />
      </div>
      <Notice>
        Chỉ quản trị dữ liệu được quyết định. SQL bị cấm không thuộc luồng phê duyệt; quyền và nội
        dung truy vấn phải được kiểm tra lại trước khi thực thi.
      </Notice>
      {success && (
        <div className="ap-success" role="status">
          <CheckCircle2 size={19} />
          <span>{success}</span>
          <button
            type="button"
            className="icon-button"
            aria-label="Ẩn thông báo"
            onClick={() => setSuccess('')}
          >
            <X size={16} />
          </button>
        </div>
      )}
      <section className="ap-filter-panel" aria-label="Lọc yêu cầu phê duyệt">
        <div className="ap-status-filters">
          {(Object.keys(approvalStatusLabels) as Approval['status'][]).map((status) => (
            <button
              type="button"
              key={status}
              aria-pressed={tab === status}
              className={tab === status ? 'active' : ''}
              onClick={() => setTab(status)}
            >
              {approvalStatusLabels[status]}
              <span>{!q.data ? '—' : counts[status]}</span>
            </button>
          ))}
        </div>
        <div className="ap-filter-controls">
          <label className="ap-search">
            <Search size={18} />
            <input
              aria-label="Tìm mã yêu cầu, người gửi hoặc SQL"
              placeholder="Tìm mã, người gửi hoặc bảng trong SQL…"
              value={search}
              onChange={(event) => setSearch(event.target.value)}
            />
          </label>
          <select
            aria-label="Lọc theo ngưỡng chi phí"
            value={cost}
            onChange={(event) => setCost(event.target.value as CostFilter)}
          >
            <option value="all">Mọi mức chi phí</option>
            <option value="over">Vượt ngưỡng</option>
            <option value="within">Trong ngưỡng</option>
            <option value="unknown">Chưa có thông tin</option>
          </select>
          <select
            aria-label="Sắp xếp yêu cầu"
            value={sort}
            onChange={(event) => setSort(event.target.value as typeof sort)}
          >
            <option value="newest">Mới nhất trước</option>
            <option value="oldest">Cũ nhất trước</option>
            <option value="cost">Chi phí cao trước</option>
          </select>
          {(search.trim() || cost !== 'all') && (
            <Button variant="ghost" onClick={clearFilters}>
              <X size={15} /> Xóa bộ lọc
            </Button>
          )}
        </div>
      </section>
      {q.error && (
        <ErrorState
          error={q.error}
          retry={() => {
            void q.refetch();
          }}
        />
      )}
      {q.isPending ? (
        <Loading label="Đang tải hàng đợi phê duyệt…" />
      ) : filtered.length ? (
        <div className="ap-list">
          {filtered.map((approval) => (
            <article className="ap-card" key={approval.approval_id}>
              <header className="ap-card-header">
                <div className="ap-card-title">
                  <span className={`ap-request-icon ap-icon-${approval.status}`}>
                    <ClipboardCheck size={23} />
                  </span>
                  <div>
                    <div className="ap-title-line">
                      <h2>{approval.title || 'Yêu cầu truy vấn'}</h2>
                      <ApprovalStatus approval={approval} />
                    </div>
                    <ApprovalMetadata approval={approval} />
                    <small className="ap-id">{approval.approval_id}</small>
                  </div>
                </div>
                <div className="ap-actions">
                  <Button variant="secondary" onClick={() => setDetailId(approval.approval_id)}>
                    <Eye size={16} /> Chi tiết
                  </Button>
                  <ApprovalActions approval={approval} busy={busy} onDecision={confirm} />
                </div>
              </header>
              <ApprovalBody
                approval={approval}
                busy={busy}
                onDetails={() => setDetailId(approval.approval_id)}
                onDecision={confirm}
              />
            </article>
          ))}
        </div>
      ) : (
        !q.error && (
          <section className="ap-card">
            <Empty
              title={
                search.trim() || cost !== 'all'
                  ? 'Không tìm thấy yêu cầu phù hợp'
                  : tab === 'pending'
                    ? 'Không còn yêu cầu chờ duyệt'
                    : 'Chưa có yêu cầu ở trạng thái này'
              }
              description={
                search.trim() || cost !== 'all'
                  ? 'Thử thay đổi từ khóa hoặc mức chi phí.'
                  : 'Danh sách tự cập nhật mỗi 15 giây.'
              }
              action={
                search.trim() || cost !== 'all' ? (
                  <Button variant="secondary" onClick={clearFilters}>
                    Xóa bộ lọc
                  </Button>
                ) : undefined
              }
            />
          </section>
        )
      )}
      {!q.isPending && (
        <p className="ap-list-footer">
          Hiển thị {filtered.length} / {counts[tab]} yêu cầu{' '}
          {approvalStatusLabels[tab].toLowerCase()}. Tự cập nhật mỗi 15 giây.
        </p>
      )}

      {detailId && (
        <Modal
          title="Chi tiết yêu cầu phê duyệt"
          wide
          drawer
          onClose={() => {
            if (!busy) setDetailId(null);
          }}
          footer={
            detail ? (
              <div className="ap-modal-footer-actions">
                <Button variant="secondary" disabled={busy} onClick={() => setDetailId(null)}>
                  Đóng
                </Button>
                <div className="ap-actions">
                  <ApprovalActions approval={detail} busy={busy} onDecision={confirm} />
                </div>
              </div>
            ) : undefined
          }
        >
          {detail ? (
            <div className="ap-detail">
              <div>
                <div className="ap-title-line">
                  <h2>{detail.title || 'Yêu cầu truy vấn'}</h2>
                  <ApprovalStatus approval={detail} />
                </div>
                <ApprovalMetadata approval={detail} />
              </div>
              <dl className="ap-identifiers">
                <div>
                  <dt>Mã yêu cầu</dt>
                  <dd>{detail.approval_id}</dd>
                </div>
                <div>
                  <dt>Mã lượt xử lý</dt>
                  <dd>{detail.run_id}</dd>
                </div>
                {detail.session_id && (
                  <div>
                    <dt>Mã phiên</dt>
                    <dd>{detail.session_id}</dd>
                  </div>
                )}
              </dl>
              <ApprovalBody approval={detail} detailed busy={busy} onDecision={confirm} />
              <Notice>
                Phê duyệt không cấp quyền đọc hội thoại của người khác. Kết quả truy vấn vẫn tuân
                theo phạm vi của người yêu cầu.
              </Notice>
            </div>
          ) : (
            <Empty
              title="Yêu cầu không còn trong danh sách"
              description="Yêu cầu có thể đã được thay đổi hoặc không còn quyền truy cập."
              action={<Button onClick={() => setDetailId(null)}>Đóng</Button>}
            />
          )}
        </Modal>
      )}

      {selected && (
        <Modal
          title={
            selected.decision === 'reject'
              ? 'Xác nhận từ chối'
              : selected.decision === 'use_alternative'
                ? 'Xác nhận phương án thay thế'
                : 'Xác nhận phê duyệt'
          }
          className="ap-confirm-modal"
          onClose={() => {
            if (!busy) setSelected(null);
          }}
          footer={
            <div className="ap-modal-footer-actions">
              <Button
                type="button"
                variant="secondary"
                disabled={busy}
                onClick={() => setSelected(null)}
              >
                Hủy bỏ
              </Button>
              <Button
                type="submit"
                form="ap-confirm-form"
                busy={busy}
                variant={selected.decision === 'reject' ? 'danger' : 'primary'}
                disabled={stale || (selected.decision === 'use_alternative' && !chosenAlternative)}
              >
                {selected.decision === 'reject' ? <X size={16} /> : <Check size={16} />}
                {selected.decision === 'reject' ? 'Xác nhận từ chối' : 'Xác nhận phê duyệt'}
              </Button>
            </div>
          }
        >
          <form
            id="ap-confirm-form"
            className="ap-confirm"
            onSubmit={(event) => {
              event.preventDefault();
              void decide();
            }}
          >
            <div className="ap-confirm-summary">
              <div className="ap-title-line">
                <h3>{selected.approval.title || 'Yêu cầu truy vấn'}</h3>
                <ApprovalStatus approval={selected.approval} />
              </div>
              <ApprovalMetadata approval={selected.approval} />
              <p className="ap-id">{selected.approval.approval_id}</p>
            </div>
            {stale && (
              <Notice tone="warning">
                Yêu cầu đã thay đổi hoặc đã được xử lý. Không thể gửi quyết định từ bản đang xem.
                {current?.status === 'pending' && (
                  <Button
                    type="button"
                    variant="secondary"
                    disabled={busy}
                    onClick={() => confirm(current, selected.decision)}
                  >
                    Đọc bản mới
                  </Button>
                )}
              </Notice>
            )}
            <fieldset disabled={busy || stale}>
              {selected.decision === 'use_alternative' && (
                <label className="field">
                  Phương án thay thế
                  <select
                    required
                    value={alternative}
                    onChange={(event) => setAlternative(event.target.value)}
                  >
                    {selected.approval.alternatives?.map((item) => (
                      <option key={item.alternative_id} value={item.alternative_id}>
                        {item.title}
                      </option>
                    ))}
                  </select>
                </label>
              )}
              <section className="ap-confirm-sql">
                <div className="ap-section-heading">
                  <h3>
                    {selected.decision === 'use_alternative'
                      ? 'SQL phương án thay thế'
                      : 'SQL của yêu cầu'}
                  </h3>
                  <Badge>Truy vấn chỉ đọc</Badge>
                </div>
                {selected.decision === 'use_alternative' ? (
                  chosenAlternative?.sql_safe ? (
                    <CodeBlock sql={chosenAlternative.sql_safe} />
                  ) : (
                    <Notice>
                      Chưa có SQL cho phương án này. Quyền và chi phí vẫn cần được kiểm tra trước
                      khi thực thi.
                    </Notice>
                  )
                ) : (
                  <CodeBlock sql={selected.approval.sql_safe} />
                )}
              </section>
              {selected.decision !== 'use_alternative' && (
                <ApprovalResources approval={selected.approval} />
              )}
              {selected.decision === 'use_alternative' && (
                <div className="ap-choice-summary">
                  <div>
                    <span>Chi phí phương án</span>
                    <strong>{estimate(chosenAlternative?.estimated_cost)}</strong>
                  </div>
                  <div>
                    <span>Chi phí yêu cầu gốc</span>
                    <strong>{estimate(selected.approval.estimated_cost)}</strong>
                  </div>
                  <p>
                    Quyết định áp dụng cho phương án đang chọn. Các giá trị chi phí đều là ước tính.
                  </p>
                </div>
              )}
              <label className="field">
                Ghi chú (tùy chọn)
                <textarea
                  rows={3}
                  maxLength={2000}
                  value={reason}
                  onChange={(event) => setReason(event.target.value)}
                  placeholder="Nhập lý do hoặc lưu ý cho quyết định…"
                />
              </label>
            </fieldset>
            {error != null && <ErrorState error={error} />}
          </form>
        </Modal>
      )}
      <Link className="back-link" to="/chat">
        ← Về hội thoại của tôi
      </Link>
    </div>
  );
}
