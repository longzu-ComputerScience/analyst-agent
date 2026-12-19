import { describe, expect, it } from 'vitest';
import { periodRange, type PeriodKind } from '../src/features/reports/period';
describe('report periods', () => {
  it('handles leap-year February', () => {
    expect(periodRange('month', '2024-02', 2026, 1)).toMatchObject({
      start_date: '2024-02-01',
      end_date: '2024-02-29',
    });
  });
  it('handles quarter boundaries', () => {
    expect(periodRange('quarter', '2026-09', 2026, 3)).toMatchObject({
      start_date: '2026-07-01',
      end_date: '2026-09-30',
    });
  });
  it('handles a full year', () => {
    expect(periodRange('year', '2026-09', 2026, 3)).toMatchObject({
      start_date: '2026-01-01',
      end_date: '2026-12-31',
    });
  });
  it('handles ISO week years and rejects a missing week 53', () => {
    expect(periodRange('week', '', 2020, 1, 53)).toEqual({
      label: 'tuần 53/2020',
      start_date: '2020-12-28',
      end_date: '2021-01-03',
    });
    expect(() => periodRange('week', '', 2021, 1, 53)).toThrow();
  });

  it('rejects invalid date ranges', () => {
    expect(() => periodRange('month', '2026-13', 2026, 3)).toThrow();
    expect(() => periodRange('month', '2026-09-junk', 2026, 3)).toThrow();
    expect(() => periodRange('month', '2026-9', 2026, 3)).toThrow();
    expect(() => periodRange('quarter', '2026-09', 2026, 1.5)).toThrow();
    expect(() => periodRange('quarter', '2026-09', 2026, 0)).toThrow();
    expect(() => periodRange('day' as PeriodKind, '2026-09', 2026, 3)).toThrow();
  });
});
