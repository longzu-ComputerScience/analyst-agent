import { Download, Eye, FileText, X } from 'lucide-react';
import type { BusinessReport, ReportKpi, Run } from '../../api/contracts';
import { AnswerView, PlotlyChart, RunProgress } from '../../components/analysis';
import { Badge, Button, Empty, Notice, Stat, number } from '../../components/ui';
import { scopeLabel } from '../../app/auth';
import { reportPeriod, reportState } from './reportModel';

function kpiValue(kpi: ReportKpi, value: number | null) {
  return value == null ? '—' : `${number(value)} ${kpi.unit}`;
}

export function ReportDetails({
  run,
  events,
  connection,
  busy,
  onOpenHtml,
  onClose,
}: {
  run: Run;
  events: Parameters<typeof RunProgress>[0]['events'];
  connection: string | null;
  busy: boolean;
  onOpenHtml: (report: BusinessReport, download?: boolean) => void;
  onClose: () => void;
}) {
  const report = run.result?.business_report;
  const ready = reportState(run) === 'ready';
  const insufficientData = run.error?.code === 'REPORT_INSUFFICIENT_DATA';
  const { kind } = reportPeriod(run);
  const requiredData =
    kind === 'quarter' || kind === 'year'
      ? 'Chọn kỳ và phạm vi có đơn hàng trong ít nhất hai tháng.'
      : kind === 'week' || kind === 'month'
        ? 'Chọn kỳ và phạm vi có đơn hàng trong ít nhất hai ngày.'
        : 'Chọn tuần hoặc tháng có đơn hàng trong ít nhất hai ngày, hoặc quý hoặc năm có đơn hàng trong ít nhất hai tháng.';
  return (
    <>
      <div className="rp-detail-heading">
        <div>
          <span className="rp-eyebrow">CHI TIẾT LƯỢT BÁO CÁO</span>
          <h2>
            <FileText size={22} /> {report?.title || run.question || 'Báo cáo đang xử lý'}
          </h2>
          <p>
            {report?.period || 'Theo kỳ đã yêu cầu'}
            {report?.scope || report?.requested_scope
              ? ` · ${scopeLabel((report.scope || report.requested_scope)!)}`
              : ''}
            {report?.data_cutoff ? ` · Chốt dữ liệu ${report.data_cutoff}` : ''}
          </p>
        </div>
        <Button variant="ghost" aria-label="Đóng chi tiết báo cáo" onClick={onClose}>
          <X size={18} />
        </Button>
      </div>
      <RunProgress run={run} events={events} connection={connection} />
      {report ? (
        <>
          <div className="rp-report-intro">
            <p>{report.summary || 'Báo cáo chưa có phần tóm tắt.'}</p>
            <div className="rp-actions">
              <Button
                variant="secondary"
                disabled={!ready || busy}
                onClick={() => onOpenHtml(report)}
              >
                <Eye size={16} /> Xem HTML
              </Button>
              <Button disabled={!ready || busy} onClick={() => onOpenHtml(report, true)}>
                <Download size={16} /> Tải HTML
              </Button>
            </div>
          </div>
          {!!report.kpis?.length && (
            <div className="rp-detail-kpis">
              {report.kpis.map((kpi, index) => {
                if ('name' in kpi) {
                  const change =
                    kpi.delta_pct == null ? '' : ` · ${number(kpi.delta_pct)}% so với kỳ trước`;
                  return (
                    <Stat
                      key={kpi.name}
                      label={kpi.label}
                      value={kpiValue(kpi, kpi.value)}
                      hint={`Kỳ trước ${kpiValue(kpi, kpi.prev)} · Cùng kỳ ${kpiValue(kpi, kpi.yoy)}${change}`}
                    />
                  );
                }
                return (
                  <Stat
                    key={index}
                    label={kpi.label}
                    value={kpi.value}
                    hint={
                      kpi.change == null
                        ? 'Chưa có số liệu so sánh'
                        : `${number(kpi.change)}% so với kỳ trước`
                    }
                  />
                );
              })}
            </div>
          )}
          {!!report.charts?.length && (
            <div className="rp-charts">
              {report.charts.map((chart, index) => (
                <div className="rp-chart" key={index}>
                  <PlotlyChart spec={chart} />
                </div>
              ))}
            </div>
          )}
          {!!report.highlights?.length && (
            <section className="rp-highlights">
              <h3>Điểm đáng chú ý</h3>
              <ul>
                {report.highlights.map((item, index) => (
                  <li key={index}>
                    {typeof item === 'string' ? item : item.text}
                    {typeof item !== 'string' && !!item.event_refs.length && (
                      <small> [{item.event_refs.join(', ')}]</small>
                    )}
                  </li>
                ))}
              </ul>
            </section>
          )}
          {!!report.events?.length && (
            <section className="rp-sources">
              <h3>Nhật ký sự kiện</h3>
              {report.events.map((event) => (
                <div className="source-item" key={event.event_id}>
                  <h3>{event.event_name}</h3>
                  <p>{event.event_description}</p>
                  <small>
                    {event.event_id} · {event.event_date} ·{' '}
                    {scopeLabel(
                      ({ BAC: 'north', TRUNG: 'central', NAM: 'south' } as Record<string, string>)[
                        event.region_id || ''
                      ] || 'all',
                    )}
                  </small>
                </div>
              ))}
            </section>
          )}
          {report.caveats?.map((text, index) => (
            <Notice key={index} tone="warning">
              {text}
            </Notice>
          ))}
          {!!report.citations?.length && (
            <section className="rp-sources">
              <h3>Nguồn và định nghĩa</h3>
              {report.citations.map((citation) => (
                <div className="source-item" key={citation.id}>
                  <h3>
                    {citation.title} {citation.version && <Badge>{citation.version}</Badge>}
                  </h3>
                  <p>{citation.content}</p>
                  <small>{citation.source_ref || citation.id}</small>
                </div>
              ))}
            </section>
          )}
        </>
      ) : run.result?.sql_answer ? (
        <AnswerView run={run} />
      ) : ['failed', 'cancelled'].includes(run.status) ? (
        <Empty
          title={
            insufficientData
              ? 'Cần thêm dữ liệu để xuất báo cáo'
              : run.status === 'failed' ? 'Lượt chạy chưa tạo được báo cáo' : 'Lượt tạo báo cáo đã dừng'
          }
          description={
            insufficientData
              ? `Báo cáo cần ít nhất hai biểu đồ. ${requiredData}`
              : run.error?.message || 'Có thể tạo lượt mới với kỳ và phạm vi phù hợp.'
          }
        />
      ) : run.status === 'succeeded' ? (
        <Empty
          title="Lượt đã kết thúc nhưng chưa có báo cáo HTML"
          description="Xem thông báo xử lý hoặc thử lại bằng một lượt mới."
        />
      ) : null}
    </>
  );
}
