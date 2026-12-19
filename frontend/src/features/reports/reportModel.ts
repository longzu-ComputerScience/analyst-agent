import type { BusinessReport, DemoUser, Run } from '../../api/contracts';
import type { PeriodKind } from './period';
import { isoWeek, periodRange } from './period';

export type ReportState =
  | 'ready'
  | 'processing'
  | 'waiting'
  | 'failed'
  | 'cancelled'
  | 'unavailable';
export const reportStateLabels: Record<ReportState, string> = {
  ready: 'Sẵn sàng',
  processing: 'Đang xử lý',
  waiting: 'Chờ phản hồi',
  failed: 'Không thành công',
  cancelled: 'Đã dừng',
  unavailable: 'Chưa có báo cáo',
};
export interface ReportEntry {
  run: Run;
  report?: BusinessReport;
  title: string;
  period: string;
  kind?: PeriodKind;
  scope?: string;
  creator: string;
  createdAt?: string;
  state: ReportState;
}

export function reportState(run: Run): ReportState {
  if (run.status === 'failed') return 'failed';
  if (run.status === 'cancelled') return 'cancelled';
  if (run.status === 'waiting_approval' || run.status === 'waiting_input') return 'waiting';
  if (run.status === 'queued' || run.status === 'running') return 'processing';
  return run.status === 'succeeded' && run.result?.business_report?.report_id
    ? 'ready'
    : 'unavailable';
}

/** Recognize full calendar periods without assuming every range is a month. */
export function calendarPeriod(start?: string, end?: string) {
  if (!start || !end || !/^\d{4}-\d{2}-\d{2}$/.test(start)) return null;
  const { year: isoYear, week } = isoWeek(new Date(`${start}T00:00:00Z`));
  if (isoYear >= 1900 && isoYear <= 2100) {
    const range = periodRange('week', '', isoYear, 1, week);
    if (range.start_date === start && range.end_date === end)
      return { ...range, kind: 'week' as const };
  }
  if (!start.endsWith('-01')) return null;
  const year = Number(start.slice(0, 4)),
    month = Number(start.slice(5, 7));
  const quarter = Math.floor((month - 1) / 3) + 1;
  for (const kind of ['year', 'quarter', 'month'] as const) {
    try {
      const range = periodRange(kind, start.slice(0, 7), year, quarter);
      if (range.start_date === start && range.end_date === end) return { ...range, kind };
    } catch {
      /* Not a supported calendar period. */
    }
  }
  return null;
}

export function reportPeriod(run: Run) {
  const report = run.result?.business_report;
  const input = run.options?.period as { start_date?: string; end_date?: string } | undefined;
  const range = calendarPeriod(
    report?.period_start || input?.start_date,
    report?.period_end || input?.end_date,
  );
  const text = report?.period || range?.label || run.question || '';
  const normalized = normalizeSearch(text);
  const kind =
    report?.period_kind ||
    range?.kind ||
    (/\b(tuan|week)\b/.test(normalized)
      ? 'week'
      : /\b(thang|month)\b/.test(normalized)
        ? 'month'
        : /\b(quy|quarter)\b/.test(normalized)
          ? 'quarter'
          : /\b(nam|year)\b/.test(normalized)
            ? 'year'
            : undefined);
  return { label: report?.period || range?.label || 'Theo yêu cầu', kind };
}

export function collectReports(runs: Run[], user: DemoUser): ReportEntry[] {
  const latest = new Map<string, Run>();
  for (const run of runs) latest.set(run.run_id, run);
  return [...latest.values()]
    .filter((run) => run.mode === 'business_report' || !!run.result?.business_report)
    .map((run) => {
      const report = run.result?.business_report;
      const period = reportPeriod(run);
      return {
        run,
        report,
        title: report?.title || run.question || 'Báo cáo kinh doanh',
        period: period.label,
        kind: period.kind,
        scope:
          report?.requested_scope ||
          (typeof run.options?.requested_scope === 'string'
            ? run.options.requested_scope
            : undefined),
        creator: report?.created_by?.display_name || user.display_name,
        createdAt: report?.created_at || run.created_at,
        state: reportState(run),
      };
    })
    .sort((a, b) => (Date.parse(b.createdAt || '') || 0) - (Date.parse(a.createdAt || '') || 0));
}

export const normalizeSearch = (value: string) =>
  value
    .normalize('NFD')
    .replace(/\p{Diacritic}/gu, '')
    .replace(/[đĐ]/g, 'd')
    .toLowerCase()
    .trim();

export function filterReports(
  entries: ReportEntry[],
  filters: {
    query: string;
    kind: 'all' | PeriodKind;
    scope: string;
    state: 'all' | ReportState;
  },
) {
  const query = normalizeSearch(filters.query);
  return entries.filter(
    (entry) =>
      (filters.kind === 'all' || entry.kind === filters.kind) &&
      (filters.scope === 'any' || entry.scope === filters.scope) &&
      (filters.state === 'all' || entry.state === filters.state) &&
      (!query ||
        normalizeSearch(`${entry.title} ${entry.creator} ${entry.period}`).includes(query)),
  );
}

export function allowedReportScopes(user: DemoUser) {
  if (user.enabled === false || !user.scopes?.includes('data:read')) return [];
  if (user.role === 'marketing_analyst') return ['all', 'north', 'central', 'south'];
  if (user.role === 'regional_manager' && ['north', 'central', 'south'].includes(user.region_scope))
    return [user.region_scope];
  return [];
}

export const reportFilename = (reportId: string) =>
  `report-${reportId.replace(/[^a-zA-Z0-9_-]/g, '-')}.html`;

export function initialReportPeriod(now = new Date()) {
  const parts = new Intl.DateTimeFormat('en-CA', {
    timeZone: 'Asia/Ho_Chi_Minh',
    year: 'numeric',
    month: '2-digit',
  }).formatToParts(now);
  let year = Number(parts.find((part) => part.type === 'year')!.value);
  let month = Number(parts.find((part) => part.type === 'month')!.value) - 1;
  if (!month) {
    month = 12;
    year--;
  }
  return {
    month: `${year}-${String(month).padStart(2, '0')}`,
    year,
    quarter: Math.floor((month - 1) / 3) + 1,
  };
}
