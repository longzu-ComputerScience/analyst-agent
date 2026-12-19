import { createElement } from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { describe, expect, it } from 'vitest';
import { AnswerView, DataTable } from '../src/components/analysis';
import type { Run } from '../src/api/contracts';

describe('UC1 canonical result', () => {
  it('displays selected groups by month ascending without changing the selection or source rows', () => {
    const result = {
      columns: [
        { name: 'Tháng', type: 'date' },
        { name: 'Kênh bán', type: 'text' },
      ],
      rows: [
        { Tháng: '2025-05-01', 'Kênh bán': 'May' },
        { Tháng: '2025-03-01', 'Kênh bán': 'March' },
        { Tháng: '2025-04-01', 'Kênh bán': 'April' },
      ],
    };
    const html = renderToStaticMarkup(createElement(DataTable, { result }));
    expect(html.indexOf('March')).toBeLessThan(html.indexOf('April'));
    expect(html.indexOf('April')).toBeLessThan(html.indexOf('May'));
    expect(html).toContain('Tháng tăng dần');
    expect(result.rows[0]['Kênh bán']).toBe('May');
  });
  it('waits for animated text before mounting tables; historical answers show immediately', () => {
    const run: Run = {
      request_id: 'q',
      run_id: 'r',
      session_id: 's',
      status: 'succeeded',
      interaction: null,
      error: null,
      result: {
        sql_answer: {
          status: 'ok',
          answer_text: 'Có kết quả bên dưới.',
          result_preview: [{ total: 42 }],
          sql: 'SELECT 42',
        },
      },
    };
    const typing = renderToStaticMarkup(createElement(AnswerView, { run, animate: true }));
    expect(typing).not.toContain('<table');
    expect(typing).not.toContain('Bảng dữ liệu');
    const history = renderToStaticMarkup(createElement(AnswerView, { run, animate: false }));
    expect(history).toContain('<table');
    expect(history).toContain('42');
  });
  it('uses Vietnamese column labels while reading cells by the original alias', () => {
    const run: Run = {
      request_id: 'req',
      run_id: 'run',
      session_id: 'session',
      status: 'succeeded',
      interaction: null,
      error: null,
      result: {
        sql_answer: {
          status: 'ok',
          answer_text: 'Có 623.590 khách hàng.',
          result_preview: [{ unique_customers_with_orders: 623590 }],
          column_labels: { unique_customers_with_orders: 'Số khách hàng đã có đơn hàng' },
        },
      },
    };
    const html = renderToStaticMarkup(createElement(AnswerView, { run }));
    expect(html).toContain('Số khách hàng đã có đơn hàng');
    expect(html).toContain('623.590');
    expect(html).not.toContain('unique_customers_with_orders');
  });
  it('shows help as a normal assistant reply without SQL or unavailable actions', () => {
    const run = {
      result: { assistant_message: { kind: 'greeting', answer_text: 'Xin chào!' } },
    } as Run;
    const html = renderToStaticMarkup(createElement(AnswerView, { run }));
    expect(html).toContain('Xin chào!');
    expect(html).toContain('Trợ lý Việt Kết');
    expect(html).not.toContain('<button');
    expect(html).not.toContain('Chưa thể trả lời');
  });
  it.each([
    ['ok', 'Có kết quả'],
    ['no_data', 'Không có dữ liệu'],
    ['ambiguous', 'Cần làm rõ'],
    ['permission_denied', 'Không có quyền'],
    ['cannot_answer', 'Chưa thể trả lời'],
    ['error', 'Lỗi kết quả'],
  ])('renders %s with answer_text and list preview', (status, label) => {
    const run = {
      request_id: 'req',
      run_id: 'run',
      session_id: 'session',
      status: 'succeeded',
      result: {
        sql_answer: {
          status,
          answer_text: 'Đáp án UC1',
          result_preview: status === 'ok' ? [{ total: 42 }] : [],
        },
      },
      interaction: null,
      error: null,
    } as Run;
    const html = renderToStaticMarkup(createElement(AnswerView, { run }));
    expect(html).toContain(label);
    expect(html).toContain('Đáp án UC1');
    if (status === 'ok') expect(html).toContain('42');
  });
});
