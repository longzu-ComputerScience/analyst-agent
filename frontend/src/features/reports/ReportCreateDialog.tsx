import { CalendarRange, FileText, Play } from 'lucide-react';
import type { DemoUser } from '../../api/contracts';
import { scopeLabel } from '../../app/auth';
import { Button, ErrorState, Modal, Notice } from '../../components/ui';
import { periodRange, type PeriodKind } from './period';
import { allowedReportScopes } from './reportModel';
import { ReportMonthPicker } from './ReportMonthPicker';

export interface ReportFormState {
  kind: PeriodKind;
  month: string;
  year: string;
  quarter: number;
  week: number;
  scope: string;
}
export function ReportCreateDialog({
  user,
  selection,
  onChange,
  onSubmit,
  busy,
  error,
  onClose,
}: {
  user: DemoUser;
  selection: ReportFormState;
  onChange: (value: ReportFormState) => void;
  onSubmit: () => void;
  busy: boolean;
  error: unknown;
  onClose: () => void;
}) {
  let range: ReturnType<typeof periodRange> | null = null;
  try {
    range = periodRange(
      selection.kind,
      selection.month,
      Number(selection.year),
      selection.quarter,
      selection.week,
    );
  } catch {
    /* Form fields show the invalid range below. */
  }
  const scopes = allowedReportScopes(user);
  return (
    <Modal title="Tạo lượt chạy báo cáo" onClose={onClose}>
      <div className="rp-create-intro">
        <span>
          <FileText size={22} />
        </span>
        <div>
          <h3>Báo cáo kinh doanh theo kỳ</h3>
          <p>Tổng hợp chỉ số, biểu đồ, điểm đáng chú ý và báo cáo HTML.</p>
        </div>
      </div>
      <form
        className="rp-create-form"
        aria-busy={busy}
        onSubmit={(event) => {
          event.preventDefault();
          onSubmit();
        }}
      >
        <fieldset disabled={busy} className="rp-create-fields">
          <label className="field">
            Loại kỳ báo cáo
            <select
              value={selection.kind}
              onChange={(event) =>
                onChange({ ...selection, kind: event.target.value as PeriodKind })
              }
            >
              <option value="week">Theo tuần ISO</option>
              <option value="month">Theo tháng</option>
              <option value="quarter">Theo quý</option>
              <option value="year">Theo năm</option>
            </select>
          </label>
          <div className="rp-create-grid">
            {selection.kind === 'month' ? (
              <ReportMonthPicker
                value={selection.month}
                onChange={(month) => onChange({ ...selection, month })}
              />
            ) : (
              <label className="field">
                Năm báo cáo
                <input
                  type="number"
                  required
                  min={1900}
                  max={2100}
                  value={selection.year}
                  onChange={(event) => onChange({ ...selection, year: event.target.value })}
                />
              </label>
            )}
            {selection.kind === 'week' && (
              <label className="field">
                Tuần ISO
                <input
                  type="number"
                  required
                  min={1}
                  max={53}
                  value={selection.week}
                  onChange={(event) => onChange({ ...selection, week: Number(event.target.value) })}
                />
              </label>
            )}
            {selection.kind === 'quarter' && (
              <label className="field">
                Quý
                <select
                  value={selection.quarter}
                  onChange={(event) =>
                    onChange({ ...selection, quarter: Number(event.target.value) })
                  }
                >
                  {[1, 2, 3, 4].map((value) => (
                    <option key={value} value={value}>
                      Quý {value}
                    </option>
                  ))}
                </select>
              </label>
            )}
            <label className="field">
              Phạm vi dữ liệu
              <select
                value={selection.scope}
                onChange={(event) => onChange({ ...selection, scope: event.target.value })}
              >
                {scopes.map((scope) => (
                  <option key={scope} value={scope}>
                    {scopeLabel(scope)}
                  </option>
                ))}
              </select>
            </label>
          </div>
        </fieldset>
        {range ? (
          <div className="rp-period-preview">
            <CalendarRange size={20} />
            <div>
              <strong>{range.label}</strong>
              <p>
                {range.start_date.split('-').reverse().join('/')} –{' '}
                {range.end_date.split('-').reverse().join('/')}
              </p>
            </div>
          </div>
        ) : (
          <p className="text-error" role="status">
            Chọn kỳ báo cáo hợp lệ để tiếp tục.
          </p>
        )}
        <Notice>
          Báo cáo chỉ sử dụng phạm vi dữ liệu được cấp cho tài khoản. Nếu thiếu dữ liệu so sánh, kết
          quả sẽ ghi rõ giới hạn.
        </Notice>
        {error != null && <ErrorState error={error} />}
        <div className="dialog-footer">
          <Button type="button" variant="ghost" disabled={busy} onClick={onClose}>
            Hủy bỏ
          </Button>
          <Button type="submit" busy={busy} disabled={!range || !scopes.includes(selection.scope)}>
            <Play size={16} /> Bắt đầu xử lý
          </Button>
        </div>
      </form>
    </Modal>
  );
}
