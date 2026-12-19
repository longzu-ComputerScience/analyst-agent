import { describe, expect, it } from 'vitest';
import { renderToStaticMarkup } from 'react-dom/server';
import type { ContributionRow, Run } from '../src/api/contracts';
import { ContributionTable } from '../src/features/root-cause/ContributionTable';
import {
  analysisLimits,
  rootCauseReport,
  stepState,
  validateDimensions,
  verification,
} from '../src/features/root-cause/rootCauseModel';

describe('root-cause plan editing', () => {
  it('accepts allowed additions, removals and reordered dimensions', () => {
    expect(
      validateDimensions(['seller', 'category'], ['category', 'channel', 'seller']),
    ).toBeNull();
  });
  it('blocks an empty, duplicate or unapproved plan', () => {
    expect(validateDimensions([], ['category'])).toBeTruthy();
    expect(validateDimensions(['category', 'category'], ['category'])).toBeTruthy();
    expect(validateDimensions(['salary'], ['category'])).toBeTruthy();
  });
  it('does not label a pending or failed step as complete', () => {
    const step = { step_id: 'one', dimension: 'category' };
    expect(stepState(step)).toBe('pending');
    expect(stepState({ ...step, status: 'running' })).toBe('running');
    expect(stepState({ ...step, status: 'failed' })).toBe('failed');
    expect(stepState({ ...step, status: 'succeeded' })).toBe('completed');
  });
  it('maps the UC-05 plan states todo/doing/done/skipped/failed', () => {
    const step = { step_id: 's1', dimension: 'channel' };
    expect(stepState({ ...step, status: 'todo' })).toBe('pending');
    expect(stepState({ ...step, status: 'doing' })).toBe('running');
    expect(stepState({ ...step, status: 'done' })).toBe('completed');
    expect(stepState({ ...step, status: 'skipped' })).toBe('skipped');
    expect(stepState({ ...step, status: 'failed' })).toBe('failed');
  });
  it('lists the reconciliation check and the unanalyzed dimensions as limits', () => {
    const notes = analysisLimits({
      reconciliation: { total_change: -611, explained_sum: -611, gap_percent: 0, passed: true },
      unanalyzed: [{ step_id: 's4', dimension: 'product', reason: 'chạm giới hạn số truy vấn' }],
    });
    expect(notes[0]).toContain('đạt ngưỡng');
    expect(notes[1]).toContain('Sản phẩm');
  });
});

describe('contribution display', () => {
  it('preserves negative contribution and missing values, and escapes text', () => {
    const row: ContributionRow = {
      label: '<script>alert(1)</script>',
      previous: 26.1,
      current: 25.8,
      change: -0.3,
      growth_percent: null,
      share_percent: -1.69,
    };
    const html = renderToStaticMarkup(<ContributionTable rows={[row]} />);
    expect(html).toContain('-1,69%');
    expect(html).toContain('-0,3');
    expect(html).toContain('—');
    expect(html).toContain('rc-share-negative');
    expect(html).not.toContain('<script>');
    expect(html).not.toContain('NaN');
  });
});

describe('root-cause report export', () => {
  const run: Run = {
    request_id: 'req-root-cause-test',
    run_id: 'root-1',
    session_id: 'session-1',
    status: 'succeeded',
    mode: 'root_cause',
    question: '<img src=x onerror=alert(1)>',
    interaction: null,
    error: null,
    result: {
      root_cause: {
        summary: '<script>alert(1)</script>',
        caveats: ['Limits & assumptions'],
        contribution_rows: [
          {
            label: 'A & B',
            previous: null,
            current: 10,
            change: null,
            growth_percent: null,
            share_percent: 100,
          },
        ],
        steps: [
          {
            step_id: 'one',
            dimension: 'category',
            status: 'completed',
            sql: 'SELECT amount FROM orders WHERE amount < 10',
          },
        ],
      },
    },
  };
  it('exports the loaded snapshot with escaped summary, labels, question and SQL', () => {
    const html = rootCauseReport(run);
    expect(html).toContain('&lt;script&gt;');
    expect(html).not.toContain('<script>');
    expect(html).not.toContain('<img');
    expect(html).toContain('A &amp; B');
    expect(html).toContain('amount &lt; 10');
    expect(html).toContain('—');
    expect(html).toContain('root-1');
  });
  it('keeps compatibility with a backend returning the existing generic contribution table', () => {
    const html = rootCauseReport({
      ...run,
      result: {
        root_cause: {
          contribution: {
            columns: [{ name: 'Nhóm', type: 'text' }],
            rows: [{ Nhóm: '<b>Category</b>' }],
          },
        },
      },
    });
    expect(html).toContain('&lt;b&gt;Category&lt;/b&gt;');
    expect(html).not.toContain('<b>Category</b>');
  });
  it('does not export an unfinished or missing analysis result', () => {
    expect(() => rootCauseReport({ ...run, status: 'running' })).toThrow();
    expect(() => rootCauseReport({ ...run, result: null })).toThrow();
  });
});

describe('root-cause verification badge', () => {
  const reconciliation = { total_change: -611, explained_sum: -611, gap_percent: 0, passed: true };
  it('uses the UC-05 contribution reconciliation when no reviewer report exists', () => {
    expect(verification({ status: 'completed', reconciliation })).toMatchObject({
      value: 'Đã đối soát',
      passed: true,
    });
    expect(
      verification({
        status: 'completed',
        reconciliation: { ...reconciliation, gap_percent: 9, passed: false },
      }),
    ).toMatchObject({ value: 'Chưa đạt', passed: false });
  });
  it('does not show a pending check for analyses that stop before building causes', () => {
    expect(verification({ status: 'premise_false', reconciliation: null }).value).toBe(
      'Không áp dụng',
    );
    expect(verification(undefined).value).toBe('Chờ kiểm chứng');
  });
  it('prefers an explicit reviewer verdict', () => {
    expect(verification({ reconciliation }, { status: 'failed', summary: 'x' })).toMatchObject({
      value: 'Chưa đạt',
      hint: 'x',
    });
  });
});
