import { Check, Clock3, Eye, Lightbulb, UserRound, X } from 'lucide-react';
import type { Approval, Decision } from '../../api/contracts';
import { Badge, Button, CodeBlock, formatDate, number } from '../../components/ui';
import {
  approvalCostState,
  approvalStatusLabels,
  costLabels,
  validEstimate,
} from './approvalModel';

export const estimate = (value: unknown) => (validEstimate(value) ? number(value) : '—');
export const approvalDate = (value?: string) =>
  value && Number.isFinite(Date.parse(value)) ? formatDate(value) : 'Chưa có thời gian';
export function ApprovalStatus({ approval }: { approval: Approval }) {
  return (
    <Badge
      tone={
        approval.status === 'pending'
          ? 'warning'
          : approval.status === 'approved'
            ? 'success'
            : 'error'
      }
    >
      {approvalStatusLabels[approval.status]}
    </Badge>
  );
}
export function ApprovalActions({
  approval,
  busy,
  onDecision,
}: {
  approval: Approval;
  busy: boolean;
  onDecision: (approval: Approval, decision: Decision['decision'], alternative?: string) => void;
}) {
  return approval.status === 'pending' ? (
    <>
      <Button
        variant="ghost"
        className="ap-reject"
        disabled={busy}
        onClick={() => onDecision(approval, 'reject')}
      >
        <X size={16} /> Từ chối
      </Button>
      <Button disabled={busy} onClick={() => onDecision(approval, 'approve')}>
        <Check size={16} /> Phê duyệt
      </Button>
    </>
  ) : null;
}
export function ApprovalResources({ approval }: { approval: Approval }) {
  const state = approvalCostState(approval);
  const ratio =
    validEstimate(approval.estimated_cost) &&
    validEstimate(approval.cost_threshold) &&
    approval.cost_threshold > 0
      ? (approval.estimated_cost / approval.cost_threshold) * 100
      : null;
  return (
    <div className={`ap-resources ap-cost-${state}`}>
      <h3>Ước lượng tài nguyên</h3>
      <dl>
        <div>
          <dt>Chi phí ước tính</dt>
          <dd>{estimate(approval.estimated_cost)}</dd>
        </div>
        <div>
          <dt>Ngưỡng chi phí</dt>
          <dd>{estimate(approval.cost_threshold)}</dd>
        </div>
        <div>
          <dt>Số dòng ước tính</dt>
          <dd>{estimate(approval.estimated_rows)}</dd>
        </div>
      </dl>
      {ratio != null && Number.isFinite(ratio) && (
        <progress aria-label="Chi phí so với ngưỡng" max={100} value={Math.min(ratio, 100)} />
      )}
      <div className="ap-resources-status">
        {ratio != null && Number.isFinite(ratio) && <p>{number(ratio)}% ngưỡng chi phí</p>}
        <Badge tone={state === 'over' ? 'warning' : 'neutral'}>{costLabels[state]}</Badge>
      </div>
      <small>Chi phí là giá trị ước tính truy vấn, không phải số tiền thanh toán.</small>
    </div>
  );
}
export function ApprovalHistory({ approval }: { approval: Approval }) {
  if (approval.status === 'pending') return null;
  const alternative = approval.alternatives?.find(
    (item) => item.alternative_id === approval.decision?.alternative_id,
  );
  return (
    <div className="ap-decision-history">
      {approval.status === 'rejected' ? (
        <X size={17} aria-hidden="true" />
      ) : (
        <Check size={17} aria-hidden="true" />
      )}
      <div>
        <strong>
          {approval.status === 'rejected'
            ? 'Đã từ chối yêu cầu'
            : approval.decision?.decision === 'use_alternative'
              ? 'Đã duyệt phương án thay thế'
              : 'Đã phê duyệt yêu cầu'}
        </strong>
        <p>
          {approval.decided_by || 'Chưa cung cấp người xử lý'} · {approvalDate(approval.decided_at)}
        </p>
        {alternative && <p>Phương án: {alternative.title}</p>}
        {approval.decision?.reason && <p>Ghi chú: {approval.decision.reason}</p>}
      </div>
    </div>
  );
}
export function ApprovalBody({
  approval,
  detailed = false,
  busy,
  onDetails,
  onDecision,
}: {
  approval: Approval;
  detailed?: boolean;
  busy: boolean;
  onDetails?: () => void;
  onDecision: (approval: Approval, decision: Decision['decision'], alternative?: string) => void;
}) {
  return (
    <>
      <section className={`ap-sql ${detailed ? '' : 'ap-sql-preview'}`}>
        <div className="ap-section-heading">
          <h3>SQL của yêu cầu</h3>
          <Badge>Truy vấn chỉ đọc</Badge>
        </div>
        <CodeBlock sql={approval.sql_safe} />
      </section>
      <div className={detailed ? 'ap-detail-grid' : 'ap-card-grid'}>
        <section className="ap-reason">
          <h3>Lý do cần phê duyệt</h3>
          <p>{approval.reason || 'Chưa cung cấp lý do.'}</p>
        </section>
        <ApprovalResources approval={approval} />
        <section className="ap-alternatives">
          <h3>
            <Lightbulb size={17} /> Phương án thay thế
          </h3>
          {approval.alternatives?.length ? (
            detailed ? (
              <div className="ap-alternative-list">
                {approval.alternatives.map((alternative) => (
                  <article key={alternative.alternative_id}>
                    <h4>{alternative.title}</h4>
                    <p>
                      Chi phí ước tính: <strong>{estimate(alternative.estimated_cost)}</strong>
                    </p>
                    {validEstimate(alternative.estimated_cost) &&
                      validEstimate(approval.estimated_cost) &&
                      alternative.estimated_cost < approval.estimated_cost && (
                        <p>
                          Giảm {number(approval.estimated_cost - alternative.estimated_cost)} so với
                          yêu cầu gốc (ước tính).
                        </p>
                      )}
                    {alternative.sql_safe && <CodeBlock sql={alternative.sql_safe} />}
                    {approval.status === 'pending' && (
                      <Button
                        variant="secondary"
                        disabled={busy}
                        onClick={() =>
                          onDecision(approval, 'use_alternative', alternative.alternative_id)
                        }
                      >
                        Chọn phương án này
                      </Button>
                    )}
                  </article>
                ))}
              </div>
            ) : (
              <>
                <p>{approval.alternatives.length} phương án do hệ thống đề xuất.</p>
                <ul>
                  {approval.alternatives.map((item) => (
                    <li key={item.alternative_id}>
                      {item.title}
                      {validEstimate(item.estimated_cost)
                        ? ` · ${number(item.estimated_cost)}`
                        : ''}
                    </li>
                  ))}
                </ul>
                <Button variant="secondary" onClick={onDetails}>
                  <Eye size={15} /> Xem phương án
                </Button>
              </>
            )
          ) : (
            <p>Yêu cầu này chưa có phương án thay thế.</p>
          )}
        </section>
      </div>
      <ApprovalHistory approval={approval} />
    </>
  );
}
export function ApprovalMetadata({ approval }: { approval: Approval }) {
  return (
    <div className="ap-metadata">
      <span>
        <UserRound size={14} />
        {approval.requested_by || 'Chưa cung cấp người yêu cầu'}
      </span>
      <span>
        <Clock3 size={14} />
        {approvalDate(approval.created_at)}
      </span>
    </div>
  );
}
