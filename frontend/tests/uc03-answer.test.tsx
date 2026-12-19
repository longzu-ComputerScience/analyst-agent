import { renderToStaticMarkup } from 'react-dom/server';
import { describe, expect, it } from 'vitest';
import type { InsightReport, Run, RunResult } from '../src/api/contracts';
import { AnswerView } from '../src/components/analysis';

const report: InsightReport = {
  chart_spec: { type: 'bar', fields: { x: 'region', y: 'orders' }, data: [
    { type: 'bar', x: ['Bắc', 'Nam'], y: [120, 150] },
  ] },
  chart_reason: 'So sánh số đơn giữa các miền.',
  insights: [{ claim: 'Miền Nam ghi nhận 150 đơn.', evidence: [
    { column: 'region', row_key: 1, value: 'Nam' }, { column: 'orders', row_key: 1, value: 150 },
  ] }],
  caveats: ['Chỉ xét các dòng được trả về.'],
};
const render = (result: Partial<RunResult>) => {
  const run: Run = {
    request_id: 'request', run_id: 'run', session_id: 'session', status: 'succeeded',
    interaction: null, error: null,
    result: {
      sql_answer: { status: 'ok', answer_text: 'Các miền đã có đơn.',
        result_preview: [{ region: 'Bắc', orders: 120 }, { region: 'Nam', orders: 150 }],
        result_id: 'saved', chart: { data: [{ type: 'pie' }] } },
      ...result,
    },
  };
  return renderToStaticMarkup(<AnswerView run={run} />);
};

describe('UC03 chat results', () => {
  it('opens the published chart and shows its reason, claim, evidence control and caveat', () => {
    const html = render({ insight_report: report });
    for (const text of ['Biểu đồ kết quả phân tích', report.chart_reason, report.insights[0].claim,
      'Dẫn chứng', report.caveats[0]]) expect(html).toContain(text);
  });
  it.each(['table', 'none'] as const)('honors %s even when legacy chart data exists', (type) => {
    const html = render({ insight_report: { ...report, chart_spec: { type, fields: {}, data: [] } } });
    expect(html).toContain('<table');
    expect(html).not.toContain('Biểu đồ');
  });
  it('displays the expiry notice and hides the report, preview and saved-result action', () => {
    const html = render({ insight_report: report, insight_report_status: 'expired' });
    expect(html).toContain('Kết quả đã hết hạn');
    for (const text of [report.insights[0].claim, report.chart_reason, '<table', 'Biểu đồ', 'Xem kết quả đã lưu'])
      expect(html).not.toContain(text);
  });
  it('preserves chart and citation controls for a legacy run', () => {
    const html = render({ insight_report: { insights: [{ text: 'Nhận xét cũ', evidence_ref: 'step-1' }] } });
    for (const text of ['Biểu đồ', '<table', 'Nhận xét cũ', '[step-1]']) expect(html).toContain(text);
  });
});
