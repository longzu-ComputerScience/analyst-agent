import type { Approval, Decision, DemoUser } from '../../api/contracts';

export function canApprove(user: Pick<DemoUser, 'role' | 'scopes'>) {
  return user.role === 'data_admin' && !!user.scopes?.includes('approval:decide');
}

export const approvalStatusLabels: Record<Approval['status'], string> = {
  pending: 'Chờ duyệt',
  approved: 'Đã duyệt',
  rejected: 'Đã từ chối',
};
export type CostFilter = 'all' | 'over' | 'within' | 'unknown';
export const costLabels = {
  over: 'Vượt ngưỡng chi phí',
  within: 'Trong ngưỡng chi phí',
  unknown: 'Chưa đủ thông tin chi phí',
};
export const validEstimate = (value: unknown): value is number =>
  typeof value === 'number' && Number.isFinite(value) && value >= 0;
export function approvalCostState(approval: Approval): Exclude<CostFilter, 'all'> {
  if (!validEstimate(approval.estimated_cost) || !validEstimate(approval.cost_threshold))
    return 'unknown';
  return approval.estimated_cost > approval.cost_threshold ? 'over' : 'within';
}
const normalize = (text: string) =>
  text
    .normalize('NFD')
    .replace(/\p{Diacritic}/gu, '')
    .replace(/[đĐ]/g, 'd')
    .toLowerCase()
    .trim();
export function filterApprovals(
  approvals: Approval[],
  filters: {
    status: Approval['status'];
    search: string;
    cost: CostFilter;
    sort: 'newest' | 'oldest' | 'cost';
  },
) {
  const query = normalize(filters.search);
  return approvals
    .filter(
      (approval) =>
        approval.status === filters.status &&
        (filters.cost === 'all' || approvalCostState(approval) === filters.cost) &&
        (!query ||
          normalize(
            [
              approval.approval_id,
              approval.title,
              approval.requested_by,
              approval.sql_safe,
              approval.reason,
              approval.run_id,
            ].join(' '),
          ).includes(query)),
    )
    .sort((a, b) => {
      if (filters.sort === 'cost') {
        const diff =
          (validEstimate(b.estimated_cost) ? b.estimated_cost : -1) -
          (validEstimate(a.estimated_cost) ? a.estimated_cost : -1);
        if (diff) return diff;
      }
      const diff = (Date.parse(b.created_at || '') || 0) - (Date.parse(a.created_at || '') || 0);
      return filters.sort === 'oldest' ? -diff : diff;
    });
}

/** Compare the data the reviewer actually saw, independent of object key order. */
export function approvalFingerprint(approval: Approval) {
  return JSON.stringify([
    approval.approval_id,
    approval.run_id,
    approval.session_id,
    approval.title,
    approval.requested_by,
    approval.created_at,
    approval.status,
    approval.sql_safe,
    approval.reason,
    approval.estimated_cost,
    approval.cost_threshold,
    approval.estimated_rows,
    approval.alternatives?.map((alt) => [
      alt.alternative_id,
      alt.title,
      alt.estimated_cost,
      alt.sql_safe,
    ]),
  ]);
}
export function decisionPayload(
  approval: Approval,
  decision: Decision['decision'],
  reason: string,
  alternative: string,
): Decision {
  if (approval.status !== 'pending')
    throw new Error('Yêu cầu đã được xử lý. Hãy tải lại danh sách.');
  if (!['approve', 'reject', 'use_alternative'].includes(decision))
    throw new Error('Quyết định không hợp lệ.');
  if (reason.trim().length > 2000) throw new Error('Ghi chú không được vượt quá 2.000 ký tự.');
  if (
    decision === 'use_alternative' &&
    !approval.alternatives?.some((item) => item.alternative_id === alternative)
  )
    throw new Error('Chọn phương án thay thế có trong yêu cầu hiện tại.');
  return {
    decision,
    ...(reason.trim() ? { reason: reason.trim() } : {}),
    ...(decision === 'use_alternative' ? { alternative_id: alternative } : {}),
  };
}
