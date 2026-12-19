import { describe, expect, it } from 'vitest';
import type { Run } from '../src/api/contracts';
import { demoUsers } from '../src/mocks/server';
import {
  allowedReportScopes,
  calendarPeriod,
  collectReports,
  filterReports,
  initialReportPeriod,
  reportFilename,
  reportPeriod,
  reportState,
} from '../src/features/reports/reportModel';

const user = demoUsers[0];
const makeRun = (override: Partial<Run> = {}): Run => ({
  request_id: 'req-report-test',
  run_id: 'report-run',
  session_id: 'session',
  mode: 'business_report',
  status: 'succeeded',
  result: { business_report: { report_id: 'report-1', title: 'Báo cáo Điện tử' } },
  interaction: null,
  error: null,
  ...override,
});

describe('report list behavior', () => {
  it.each([
    ['queued', 'processing'],
    ['running', 'processing'],
    ['waiting_input', 'waiting'],
    ['waiting_approval', 'waiting'],
    ['failed', 'failed'],
    ['cancelled', 'cancelled'],
    ['succeeded', 'ready'],
  ] as const)('maps %s without marking unfinished reports ready', (status, state) => {
    expect(reportState(makeRun({ status }))).toBe(state);
  });
  it('does not mark a succeeded run ready when it has no downloadable report', () => {
    expect(reportState(makeRun({ result: null }))).toBe('unavailable');
    expect(reportState(makeRun({ result: { sql_answer: { status: 'cannot_answer' } } }))).toBe(
      'unavailable',
    );
    expect(reportState(makeRun({ result: { business_report: { report_id: '' } } }))).toBe(
      'unavailable',
    );
  });
  it('uses the latest snapshot, retains pending and failed reports, and excludes chat', () => {
    const entries = collectReports(
      [
        makeRun(),
        makeRun({ status: 'running', result: null }),
        makeRun({ run_id: 'failed', status: 'failed', created_at: '2026-10-23T10:00:00Z' }),
        makeRun({ run_id: 'chat', mode: 'chat', result: null }),
      ],
      user,
    );
    expect(entries.map((entry) => [entry.run.run_id, entry.state])).toEqual([
      ['failed', 'failed'],
      ['report-run', 'processing'],
    ]);
  });
  it('recognizes full calendar periods and leaves unsupported ranges unknown', () => {
    expect(calendarPeriod('2024-02-01', '2024-02-29')?.kind).toBe('month');
    expect(calendarPeriod('2026-07-01', '2026-09-30')?.kind).toBe('quarter');
    expect(calendarPeriod('2026-01-01', '2026-12-31')?.kind).toBe('year');
    for (const [start, end] of [
      ['2026-02-01', '2026-02-29'],
      ['2026-02-01', '2026-04-30'],
      ['2026-00-01', '2026-12-31'],
      ['2026-13-01', '2026-12-31'],
    ])
      expect(calendarPeriod(start, end)).toBeNull();
    expect(reportPeriod(makeRun()).kind).toBeUndefined();
  });
  it('uses original requested options while a report is processing', () => {
    const [entry] = collectReports(
      [
        makeRun({
          status: 'queued',
          result: null,
          options: {
            period: { start_date: '2026-07-01', end_date: '2026-09-30' },
            requested_scope: 'south',
          },
        }),
      ],
      user,
    );
    expect(entry).toMatchObject({ kind: 'quarter', period: 'quý 3/2026', scope: 'south' });
    expect(collectReports([makeRun()], user)[0].scope).toBeUndefined();
  });
  it('combines period, scope, state and accent-insensitive search including creator', () => {
    const entries = collectReports(
      [
        makeRun({
          result: {
            business_report: {
              report_id: '1',
              title: 'Điện tử',
              period: 'quý 3/2026',
              requested_scope: 'all',
              created_by: { id: 'a', display_name: 'Đức Vũ' },
            },
          },
        }),
        makeRun({
          run_id: 'south',
          result: {
            business_report: {
              report_id: '2',
              title: 'Miền Nam',
              period: 'tháng 9/2026',
              requested_scope: 'south',
            },
          },
        }),
      ],
      user,
    );
    const filters = {
      query: 'DIEN TU',
      kind: 'quarter' as const,
      scope: 'all',
      state: 'ready' as const,
    };
    expect(filterReports(entries, filters).map((entry) => entry.report?.report_id)).toEqual(['1']);
    expect(filterReports(entries, { ...filters, query: 'duc vu' })).toHaveLength(1);
    expect(filterReports(entries, { ...filters, scope: 'south' })).toHaveLength(0);
    expect(
      filterReports(entries, { ...filters, query: '', kind: 'all', scope: 'any', state: 'all' }),
    ).toHaveLength(2);
  });
  it('restricts creation choices to the account scope', () => {
    expect(allowedReportScopes(demoUsers[0])).toEqual(['all', 'north', 'central', 'south']);
    expect(allowedReportScopes(demoUsers[1])).toEqual(['south']);
    expect(allowedReportScopes(demoUsers[3])).toEqual([]);
    expect(allowedReportScopes(demoUsers[2])).toEqual([]);
  });
  it('defaults to the last complete month in Vietnam including year rollover', () => {
    expect(initialReportPeriod(new Date('2026-12-31T16:59:00Z'))).toMatchObject({
      month: '2026-11',
      year: 2026,
    });
    expect(initialReportPeriod(new Date('2026-12-31T17:00:00Z'))).toMatchObject({
      month: '2026-12',
      year: 2026,
    });
    expect(initialReportPeriod(new Date('2026-02-28T17:00:00Z'))).toMatchObject({
      month: '2026-02',
    });
  });
  it('keeps generated filenames inside a single HTML filename', () => {
    expect(reportFilename('../a/<script>')).toBe('report----a--script-.html');
  });
});
