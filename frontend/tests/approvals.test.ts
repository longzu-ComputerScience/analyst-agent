import { describe, expect, it } from 'vitest';
import type { Approval } from '../src/api/contracts';
import {
  approvalCostState,
  approvalFingerprint,
  decisionPayload,
  filterApprovals,
  canApprove,
} from '../src/features/approvals/approvalModel';

const approval: Approval = {
  approval_id: 'a1',
  run_id: 'r1',
  title: 'Phân tích Điện tử',
  requested_by: 'Vũ Minh Đức',
  status: 'pending',
  sql_safe: 'SELECT * FROM order_items',
  reason: 'Vượt chi phí',
  estimated_cost: 1820,
  cost_threshold: 1000,
  created_at: '2026-10-22T10:00:00Z',
  alternatives: [{ alternative_id: 'monthly', title: 'Theo tháng', estimated_cost: 480 }],
};
describe('approval review model', () => {
  it('requires both admin role and approval scope', () => {
    expect(canApprove({ role: 'data_admin', scopes: ['approval:decide'] })).toBe(true);
    expect(canApprove({ role: 'data_admin', scopes: [] })).toBe(false);
    expect(canApprove({ role: 'marketing_analyst', scopes: ['approval:decide'] })).toBe(false);
  });
  it('classifies only known nonnegative cost estimates without inventing a risk level', () => {
    expect(approvalCostState(approval)).toBe('over');
    expect(approvalCostState({ ...approval, estimated_cost: 1000 })).toBe('within');
    expect(approvalCostState({ ...approval, estimated_cost: 0, cost_threshold: 0 })).toBe('within');
    expect(approvalCostState({ ...approval, cost_threshold: 0 })).toBe('over');
    for (const cost_threshold of [undefined, NaN, Infinity, -1])
      expect(approvalCostState({ ...approval, cost_threshold })).toBe('unknown');
    expect(approvalCostState({ ...approval, estimated_cost: NaN })).toBe('unknown');
  });
  it('combines status, accent-insensitive search, SQL search and actual cost thresholds', () => {
    const items = [
      approval,
      { ...approval, approval_id: 'a2', estimated_cost: 500 },
      { ...approval, approval_id: 'a3', status: 'approved' as const },
    ];
    const filters = {
      status: 'pending' as const,
      search: 'VU MINH DUC',
      cost: 'over' as const,
      sort: 'newest' as const,
    };
    expect(filterApprovals(items, filters).map((item) => item.approval_id)).toEqual(['a1']);
    expect(filterApprovals(items, { ...filters, search: 'order_items', cost: 'all' })).toHaveLength(
      2,
    );
    expect(filterApprovals(items, { ...filters, search: 'dien tu' })).toHaveLength(1);
    expect(filterApprovals(items, { ...filters, search: 'missing' })).toHaveLength(0);
  });
  it('sorts copies by time or cost and puts missing costs last', () => {
    const items = [
      approval,
      { ...approval, approval_id: 'a2', estimated_cost: 500, created_at: '2026-10-23T10:00:00Z' },
      { ...approval, approval_id: 'a3', estimated_cost: NaN, created_at: '2026-10-24T10:00:00Z' },
    ];
    const filters = {
      status: 'pending' as const,
      search: '',
      cost: 'all' as const,
      sort: 'newest' as const,
    };
    expect(filterApprovals(items, filters).map((item) => item.approval_id)).toEqual([
      'a3',
      'a2',
      'a1',
    ]);
    expect(
      filterApprovals(items, { ...filters, sort: 'cost' }).map((item) => item.approval_id),
    ).toEqual(['a1', 'a2', 'a3']);
    expect(
      filterApprovals(items, { ...filters, sort: 'oldest' }).map((item) => item.approval_id),
    ).toEqual(['a1', 'a2', 'a3']);
    expect(items.map((item) => item.approval_id)).toEqual(['a1', 'a2', 'a3']);
  });
  it('detects changed SQL, cost, status and alternative without depending on property order', () => {
    const fingerprint = approvalFingerprint(approval);
    expect(approvalFingerprint({ alternatives: approval.alternatives, ...approval })).toBe(
      fingerprint,
    );
    for (const changed of [
      { sql_safe: 'SELECT 1' },
      { estimated_cost: 2000 },
      { status: 'approved' as const },
      { alternatives: [{ alternative_id: 'monthly', title: 'Changed', estimated_cost: 900 }] },
    ])
      expect(approvalFingerprint({ ...approval, ...changed })).not.toBe(fingerprint);
  });
  it('sends only the decision, selected alternative and trimmed note', () => {
    expect(decisionPayload(approval, 'approve', '  Đồng ý  ', 'invalid-unused')).toEqual({
      decision: 'approve',
      reason: 'Đồng ý',
    });
    expect(decisionPayload(approval, 'reject', '  ', '')).toEqual({ decision: 'reject' });
    expect(decisionPayload(approval, 'use_alternative', '', 'monthly')).toEqual({
      decision: 'use_alternative',
      alternative_id: 'monthly',
    });
    expect(() => decisionPayload(approval, 'use_alternative', '', 'other')).toThrow();
    expect(() => decisionPayload(approval, 'approve', 'x'.repeat(2001), '')).toThrow();
    expect(() => decisionPayload({ ...approval, status: 'approved' }, 'approve', '', '')).toThrow();
  });
});
