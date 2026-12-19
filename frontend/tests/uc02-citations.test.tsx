import { createElement } from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { describe, expect, it } from 'vitest';
import { AnswerView } from '../src/components/analysis';
import type { Run } from '../src/api/contracts';

describe('UC2 source citations', () => {
  it('renders retrieved sources with version and source reference', () => {
    const run: Run = {
      request_id: 'uc2-request',
      run_id: 'uc2-run',
      session_id: 'uc2-session',
      status: 'succeeded',
      interaction: null,
      error: null,
      result: {
        assistant_message: {
          kind: 'semantic_answer',
          answer_text: 'GMV bằng tổng giá trị đơn hàng hợp lệ. [S1]',
          retrieval_mode: 'cascade',
          citations: [
            {
              id: 'S1',
              title: 'Định nghĩa GMV',
              content: 'GMV bằng tổng giá trị đơn hàng hợp lệ.',
              version: 'v2',
              source_ref: 'METRIC_GMV',
            },
          ],
        },
      },
    };

    const html = renderToStaticMarkup(createElement(AnswerView, { run, animate: false }));
    expect(html).toContain('Nguồn tri thức');
    expect(html).toContain('Định nghĩa GMV');
    expect(html).toContain('v2');
    expect(html).toContain('METRIC_GMV');
  });

  it('does not render a source section for an abstained answer', () => {
    const run: Run = {
      request_id: 'uc2-request',
      run_id: 'uc2-run',
      session_id: 'uc2-session',
      status: 'succeeded',
      interaction: null,
      error: null,
      result: {
        assistant_message: {
          kind: 'semantic_answer',
          answer_text: 'Từ điển hiện chưa có đủ thông tin để trả lời câu hỏi này.',
          citations: [],
        },
      },
    };

    const html = renderToStaticMarkup(createElement(AnswerView, { run, animate: false }));
    expect(html).not.toContain('Nguồn tri thức');
  });
});
