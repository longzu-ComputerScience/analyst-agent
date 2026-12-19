import { useId, useRef, useState } from 'react';
import { CalendarDays, ChevronDown, ChevronLeft, ChevronRight } from 'lucide-react';
import { initialReportPeriod } from './reportModel';

export function ReportMonthPicker({
  value,
  onChange,
}: {
  value: string;
  onChange: (month: string) => void;
}) {
  const id = useId();
  const trigger = useRef<HTMLButtonElement>(null);
  const [open, setOpen] = useState(false);
  const [year, setYear] = useState(() => Number(value.slice(0, 4)));
  const selectedYear = Number(value.slice(0, 4));
  const selectedMonth = Number(value.slice(5, 7));

  function close() {
    setOpen(false);
    trigger.current?.focus();
  }
  function choose(month: string) {
    onChange(month);
    close();
  }

  return (
    <div
      className="rp-month-picker"
      onKeyDown={(event) => {
        if (open && event.key === 'Escape') {
          event.preventDefault();
          event.stopPropagation();
          close();
        }
      }}
    >
      <span id={`${id}-label`}>Tháng báo cáo</span>
      <button
        ref={trigger}
        type="button"
        className="rp-month-trigger"
        aria-labelledby={`${id}-label ${id}-value`}
        aria-expanded={open}
        aria-controls={`${id}-panel`}
        onClick={() => {
          if (!open) setYear(selectedYear);
          setOpen(!open);
        }}
      >
        <CalendarDays size={19} aria-hidden="true" />
        <span id={`${id}-value`}>
          Tháng {selectedMonth}, {selectedYear}
        </span>
        <ChevronDown size={17} aria-hidden="true" />
      </button>
      {open && (
        <div
          id={`${id}-panel`}
          className="rp-month-panel"
          role="group"
          aria-labelledby={`${id}-label`}
        >
          <div className="rp-month-year">
            <button
              type="button"
              aria-label="Năm trước"
              disabled={year <= 1900}
              onClick={() => setYear(year - 1)}
            >
              <ChevronLeft size={20} aria-hidden="true" />
            </button>
            <select
              aria-label="Năm của tháng báo cáo"
              value={year}
              onChange={(event) => setYear(Number(event.target.value))}
            >
              {Array.from({ length: 201 }, (_, index) => 1900 + index).map((item) => (
                <option key={item} value={item}>
                  {item}
                </option>
              ))}
            </select>
            <button
              type="button"
              aria-label="Năm sau"
              disabled={year >= 2100}
              onClick={() => setYear(year + 1)}
            >
              <ChevronRight size={20} aria-hidden="true" />
            </button>
          </div>
          <div className="rp-month-grid">
            {Array.from({ length: 12 }, (_, index) => index + 1).map((month) => (
              <button
                key={month}
                type="button"
                aria-label={`Tháng ${month} năm ${year}`}
                aria-pressed={year === selectedYear && month === selectedMonth}
                onClick={() => choose(`${year}-${String(month).padStart(2, '0')}`)}
              >
                Tháng {month}
              </button>
            ))}
          </div>
          <div className="rp-month-footer">
            <button type="button" onClick={() => choose(initialReportPeriod().month)}>
              Tháng trước
            </button>
            <button type="button" onClick={close}>
              Đóng
            </button>
          </div>
        </div>
      )}
    </div>
  );
}
