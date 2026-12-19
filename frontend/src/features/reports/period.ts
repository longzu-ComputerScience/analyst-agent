export type PeriodKind = 'week' | 'month' | 'quarter' | 'year';
export function isoWeek(date: Date) {
  const thursday = new Date(date.getTime());
  thursday.setUTCDate(date.getUTCDate() + 4 - (date.getUTCDay() || 7));
  const year = thursday.getUTCFullYear();
  const day = (thursday.getTime() - Date.UTC(year, 0, 1)) / 86_400_000;
  return { year, week: Math.floor(day / 7) + 1 };
}

export function periodRange(
  kind: PeriodKind,
  month: string,
  year: number,
  quarter: number,
  week = 1,
) {
  if (kind === 'week') {
    if (
      !Number.isInteger(year) ||
      year < 1900 ||
      year > 2100 ||
      !Number.isInteger(week) ||
      week < 1 ||
      week > 53
    )
      throw new Error('Kỳ báo cáo không hợp lệ.');
    const jan4 = new Date(Date.UTC(year, 0, 4));
    const monday = new Date(Date.UTC(year, 0, 4 - ((jan4.getUTCDay() + 6) % 7) + (week - 1) * 7));
    if (isoWeek(monday).year !== year) throw new Error('Năm này không có tuần ISO đã chọn.');
    const sunday = new Date(monday.getTime() + 6 * 86_400_000);
    return {
      start_date: monday.toISOString().slice(0, 10),
      end_date: sunday.toISOString().slice(0, 10),
      label: `tuần ${String(week).padStart(2, '0')}/${year}`,
    };
  }
  if (
    !['month', 'quarter', 'year'].includes(kind) ||
    (kind === 'month' && !/^\d{4}-(0[1-9]|1[0-2])$/.test(month)) ||
    (kind === 'quarter' && (!Number.isInteger(quarter) || quarter < 1 || quarter > 4))
  )
    throw new Error('Kỳ báo cáo không hợp lệ.');
  const [monthYear, monthNumber] = month.split('-').map(Number);
  const actualYear = kind === 'month' ? monthYear : year;
  const startMonth = kind === 'year' ? 1 : kind === 'quarter' ? (quarter - 1) * 3 + 1 : monthNumber;
  const endMonth = kind === 'year' ? 12 : kind === 'quarter' ? startMonth + 2 : startMonth;
  if (
    !Number.isInteger(actualYear) ||
    actualYear < 1900 ||
    actualYear > 2100 ||
    !Number.isInteger(startMonth) ||
    startMonth < 1 ||
    endMonth > 12
  )
    throw new Error('Kỳ báo cáo không hợp lệ.');
  const lastDay = new Date(Date.UTC(actualYear, endMonth, 0)).getUTCDate();
  return {
    start_date: `${actualYear}-${String(startMonth).padStart(2, '0')}-01`,
    end_date: `${actualYear}-${String(endMonth).padStart(2, '0')}-${lastDay}`,
    label:
      kind === 'year'
        ? `năm ${actualYear}`
        : kind === 'quarter'
          ? `quý ${quarter}/${actualYear}`
          : `tháng ${monthNumber}/${actualYear}`,
  };
}
