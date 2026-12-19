import type { PlanStep, ReviewReport, RootCauseResult, Run } from '../../api/contracts';

export const dimensionLabel: Record<string, string> = {
  category: 'Danh mục sản phẩm',
  channel: 'Kênh bán hàng',
  region: 'Khu vực địa lý',
  seller: 'Nhà bán hàng',
  promotion: 'Chương trình khuyến mãi',
  product: 'Sản phẩm',
  order_status: 'Trạng thái đơn',
  metric: 'Thành phần chỉ số',
};

export function validateDimensions(dimensions: string[], allowed: string[]): string | null {
  if (!dimensions.length) return 'Giữ lại ít nhất một chiều phân tích.';
  if (new Set(dimensions).size !== dimensions.length)
    return 'Mỗi chiều chỉ được xuất hiện một lần.';
  if (dimensions.some((dimension) => !allowed.includes(dimension)))
    return 'Kế hoạch chứa chiều ngoài danh sách được phép. Vui lòng tải lại kế hoạch.';
  return null;
}

/** Maps both the UC-05 plan states (todo/doing/done/skipped/failed) and legacy run states. */
export function stepState(
  step: PlanStep,
): 'completed' | 'running' | 'failed' | 'skipped' | 'pending' {
  if (['completed', 'succeeded', 'done'].includes(step.status || '')) return 'completed';
  if (['running', 'doing'].includes(step.status || '')) return 'running';
  if (step.status === 'failed') return 'failed';
  if (step.status === 'skipped') return 'skipped';
  return 'pending';
}

export const stepLabels = {
  completed: 'Hoàn tất',
  running: 'Đang thực thi',
  failed: 'Chưa hoàn tất',
  skipped: 'Đã bỏ qua',
  pending: 'Chờ thực thi',
};

/** Reconciliation and unanalyzed parts are limits of the conclusion, so they are listed with caveats. */
export function analysisLimits(result?: RootCauseResult | null): string[] {
  if (!result) return [];
  const notes: string[] = [];
  const check = result.reconciliation;
  if (check)
    notes.push(
      `Kiểm tra đóng góp: tổng các yếu tố ${formatValue(check.explained_sum)} so với mức thay đổi ${formatValue(check.total_change)}, lệch ${formatValue(check.gap_percent)}% (${check.passed ? 'đạt ngưỡng ≤ 5%' : 'vượt ngưỡng 5%'}).`,
    );
  for (const item of result.unanalyzed || [])
    notes.push(
      `Chưa phân tích: ${dimensionLabel[item.dimension] || item.dimension} (${item.reason}).`,
    );
  return notes;
}

const STOPPED: Record<string, string> = {
  premise_false: 'Tiền đề sai nên không dựng nguyên nhân để đối soát.',
  incomplete_period: 'Kỳ so sánh thiếu dữ liệu nên không dựng nguyên nhân để đối soát.',
  no_change: 'Không có biến động đáng kể để đối soát.',
  no_data: 'Không có dữ liệu để đối soát.',
};

/** Verification badge: a UC-06 review when present, otherwise the UC-05 contribution reconciliation. */
export function verification(
  result?: RootCauseResult | null,
  review?: ReviewReport | null,
): { value: string; hint: string; passed: boolean } {
  if (review?.status === 'passed' || review?.status === 'failed')
    return {
      value: review.status === 'passed' ? 'Đã đối soát' : 'Chưa đạt',
      hint: review.summary || 'Kết quả cần được kiểm tra trước khi kết luận',
      passed: review.status === 'passed',
    };
  const check = result?.reconciliation;
  if (check)
    return {
      value: check.passed ? 'Đã đối soát' : 'Chưa đạt',
      hint: `Tổng đóng góp lệch ${formatValue(check.gap_percent)}% so với mức thay đổi (ngưỡng ≤ 5%)`,
      passed: check.passed,
    };
  const stopped = result?.status ? STOPPED[result.status] : undefined;
  if (stopped) return { value: 'Không áp dụng', hint: stopped, passed: false };
  return {
    value: 'Chờ kiểm chứng',
    hint: 'Kết quả cần được kiểm tra trước khi kết luận',
    passed: false,
  };
}

export const formatValue = (value?: number | null, signed = false) =>
  value == null || !Number.isFinite(value)
    ? '—'
    : `${signed && value > 0 ? '+' : ''}${new Intl.NumberFormat('vi-VN', { maximumFractionDigits: 2 }).format(value)}`;

const escapeHtml = (value: unknown) =>
  String(value ?? '').replace(
    /[&<>"']/g,
    (char) =>
      ({
        '&': '&amp;',
        '<': '&lt;',
        '>': '&gt;',
        '"': '&quot;',
        "'": '&#39;',
      })[char]!,
  );

/** Export the authorized snapshot already loaded in the UI; no new analysis is executed. */
export function rootCauseReport(run: Run): string {
  const result = run.result?.root_cause;
  if (run.status !== 'succeeded' || !result) throw new Error('Chưa có kết quả phân tích để xuất.');
  const rows = result.contribution_rows;
  const table = rows?.length
    ? `<table><thead><tr><th>Chiều / Danh mục</th><th>Kỳ trước</th><th>Kỳ này</th><th>Biến động</th><th>Tăng trưởng (%)</th><th>Đóng góp (%)</th></tr></thead><tbody>${rows.map((row) => `<tr><td>${escapeHtml(row.label)}</td>${[row.previous, row.current, row.change, row.growth_percent, row.share_percent].map((value) => `<td>${escapeHtml(formatValue(value))}</td>`).join('')}</tr>`).join('')}</tbody></table>`
    : result.contribution
      ? `<table><thead><tr>${result.contribution.columns.map((column) => `<th>${escapeHtml(column.name)}</th>`).join('')}</tr></thead><tbody>${result.contribution.rows.map((row) => `<tr>${result.contribution!.columns.map((column) => `<td>${escapeHtml(row[column.name] ?? '—')}</td>`).join('')}</tr>`).join('')}</tbody></table>`
      : '<p>Chưa có bảng đóng góp.</p>';
  return `<!doctype html><html lang="vi"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Phân tích nguyên nhân</title><style>body{font:15px/1.7 system-ui,sans-serif;color:#0d1c2e;max-width:1100px;margin:40px auto;padding:0 24px}table{border-collapse:collapse;width:100%;display:block;overflow:auto}td,th{border:1px solid #dce9ff;padding:10px;text-align:left}th{background:#eff4ff}pre{white-space:pre-wrap;overflow-wrap:anywhere;background:#f8f9ff;padding:16px}h2{margin-top:32px}</style><body><h1>Phân tích nguyên nhân</h1><p>${escapeHtml(run.question)}</p><p>Mã lượt: ${escapeHtml(run.run_id)}</p><p>Kỳ: ${escapeHtml(result.context?.period || 'Chưa cung cấp')} · Chỉ số: ${escapeHtml(result.context?.metric || 'Chưa cung cấp')} · Đơn vị: ${escapeHtml(result.contribution_summary?.unit || 'Theo dữ liệu trả về')}</p><h2>Kết luận</h2><p>${escapeHtml(result.summary || 'Chưa có kết luận.')}</p><h2>Phân rã đóng góp</h2>${table}<h2>Các bước và SQL dẫn chứng</h2>${(result.steps || []).map((step) => `<h3>${escapeHtml(dimensionLabel[step.dimension] || step.dimension)}</h3><p>${escapeHtml(stepLabels[stepState(step)])} · ${escapeHtml(step.description)}</p>${step.sql ? `<pre>${escapeHtml(step.sql)}</pre>` : '<p>Chưa có SQL được cung cấp.</p>'}`).join('')}<h2>Giới hạn</h2><ul>${(result.caveats || []).map((text) => `<li>${escapeHtml(text)}</li>`).join('')}</ul><p>Đóng góp số học không tự chứng minh quan hệ nhân quả.</p></body></html>`;
}
