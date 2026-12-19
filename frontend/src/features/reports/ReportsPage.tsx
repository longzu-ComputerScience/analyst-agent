import { useEffect, useRef, useState } from 'react';
import { useQueryClient } from '@tanstack/react-query';
import { useSearchParams } from 'react-router-dom';
import {
  Activity,
  CalendarRange,
  CheckCircle2,
  Clock3,
  Download,
  Eye,
  FileSearch,
  FileText,
  Lightbulb,
  LoaderCircle,
  Play,
  RefreshCw,
  Search,
  ShieldCheck,
  X,
} from 'lucide-react';
import { api } from '../../api/endpoints';
import { newKey } from '../../api/client';
import type { BusinessReport, Run } from '../../api/contracts';
import { reportHtml, downloadHtml } from '../../api/reports';
import { roleLabel, scopeLabel, useAuth } from '../../app/auth';
import { terminal, useRun } from '../../app/useRun';
import {
  Badge,
  Button,
  Empty,
  ErrorState,
  Loading,
  Modal,
  Notice,
  formatDate,
} from '../../components/ui';
import { periodRange, type PeriodKind } from './period';
import {
  allowedReportScopes,
  filterReports,
  initialReportPeriod,
  reportFilename,
  reportStateLabels,
  type ReportState,
} from './reportModel';
import { useReportHistory } from './useReportHistory';
import { ReportCreateDialog, type ReportFormState } from './ReportCreateDialog';
import { ReportDetails } from './ReportDetails';
import './reports.css';

export function ReportsPage() {
  const { user } = useAuth();
  const client = useQueryClient();
  const [params, setParams] = useSearchParams();
  const runId = params.get('run');
  const run = useRun(runId);
  const history = useReportHistory(user!, run.data);
  const [query, setQuery] = useState('');
  const [kindFilter, setKindFilter] = useState<'all' | PeriodKind>('all');
  const [scopeFilter, setScopeFilter] = useState('any');
  const [stateFilter, setStateFilter] = useState<'all' | ReportState>('all');
  const [create, setCreate] = useState(false);
  const [selection, setSelection] = useState<ReportFormState>(() => {
    const initial = initialReportPeriod();
    return {
      kind: 'month',
      month: initial.month,
      year: String(initial.year),
      quarter: initial.quarter,
      week: 1,
      scope: user!.region_scope,
    };
  });
  const [creating, setCreating] = useState(false);
  const [createError, setCreateError] = useState<unknown>(null);
  const [htmlError, setHtmlError] = useState<unknown>(null);
  const [htmlAction, setHtmlAction] = useState<{ id: string; download: boolean } | null>(null);
  const [viewer, setViewer] = useState<{
    report: BusinessReport;
    html: string;
  } | null>(null);
  const submitting = useRef(false);
  const ticket = useRef<{ fingerprint: string; key: string; sessionId: string } | null>(null);
  const htmlRequest = useRef<AbortController | null>(null);
  const detailRef = useRef<HTMLElement>(null);
  const errorRef = useRef<HTMLDivElement>(null);
  const scrollToDetail = useRef(!!runId);

  useEffect(() => () => htmlRequest.current?.abort(), []);
  useEffect(() => {
    if (runId && scrollToDetail.current) {
      detailRef.current?.scrollIntoView({ block: 'start', behavior: 'smooth' });
      scrollToDetail.current = false;
    }
  }, [runId]);
  useEffect(() => {
    if (
      run.data &&
      terminal(run.data) &&
      (run.data.mode === 'business_report' || run.data.result?.business_report)
    ) {
      void client.invalidateQueries({ queryKey: ['session', user!.id, run.data.session_id] });
      void client.invalidateQueries({ queryKey: ['sessions', user!.id] });
    }
  }, [run.data?.run_id, run.data?.status, client, user!.id]);
  useEffect(() => {
    if (htmlError && !viewer) errorRef.current?.scrollIntoView({ block: 'nearest' });
  }, [htmlError, viewer]);

  const visible = filterReports(history.entries, {
    query,
    kind: kindFilter,
    scope: scopeFilter,
    state: stateFilter,
  });
  const ready = history.entries.filter((entry) => entry.state === 'ready');
  const processing = history.entries.filter(
    (entry) => entry.state === 'processing' || entry.state === 'waiting',
  );
  const latest = ready[0];
  const filtered =
    !!query.trim() || kindFilter !== 'all' || scopeFilter !== 'any' || stateFilter !== 'all';
  const wrongRun =
    !!run.data?.mode && run.data.mode !== 'business_report' && !run.data.result?.business_report;
  const updatedTime = history.updatedAt
    ? new Intl.DateTimeFormat('vi-VN', {
        hour: '2-digit',
        minute: '2-digit',
        timeZone: 'Asia/Ho_Chi_Minh',
      }).format(history.updatedAt)
    : '—';

  function cancelHtml() {
    htmlRequest.current?.abort();
    htmlRequest.current = null;
    setHtmlAction(null);
  }
  function selectRun(id: string) {
    cancelHtml();
    setHtmlError(null);
    scrollToDetail.current = true;
    setParams({ run: id });
    if (id === runId) {
      detailRef.current?.scrollIntoView({ block: 'start', behavior: 'smooth' });
      scrollToDetail.current = false;
    }
  }
  function openCreate() {
    if (!allowedReportScopes(user!).length) return;
    cancelHtml();
    setCreateError(null);
    setCreate(true);
  }

  async function generate() {
    if (submitting.current) return;
    submitting.current = true;
    setCreating(true);
    setCreateError(null);
    try {
      const range = periodRange(
        selection.kind,
        selection.month,
        Number(selection.year),
        selection.quarter,
        selection.week,
      );
      if (!allowedReportScopes(user!).includes(selection.scope))
        throw new Error('Phạm vi báo cáo không thuộc tài khoản hiện tại.');
      const fingerprint = `${range.start_date}:${range.end_date}:${selection.scope}`;
      if (!ticket.current || ticket.current.fingerprint !== fingerprint) {
        const session = await api.createSession(`Báo cáo ${range.label}`);
        ticket.current = { fingerprint, key: newKey(), sessionId: session.session_id };
      }
      const options = {
        period: { kind: selection.kind, start_date: range.start_date, end_date: range.end_date },
        requested_scope: selection.scope,
      };
      const question = `Tạo báo cáo kinh doanh ${range.label}`;
      const created = await api.createRun(
        ticket.current.sessionId,
        { question, mode: 'business_report', options },
        ticket.current.key,
      );
      client.setQueryData<Run>(['run', user!.id, created.run_id], {
        ...created,
        question,
        mode: 'business_report',
        options,
        result: created.result ?? null,
        interaction: created.interaction ?? null,
        error: created.error ?? null,
      });
      ticket.current = null;
      setCreate(false);
      scrollToDetail.current = true;
      setParams({ run: created.run_id });
      void client.invalidateQueries({ queryKey: ['sessions', user!.id] });
    } catch (error) {
      setCreateError(error);
    } finally {
      submitting.current = false;
      setCreating(false);
    }
  }

  async function openHtml(report: BusinessReport, download = false) {
    htmlRequest.current?.abort();
    const controller = new AbortController();
    htmlRequest.current = controller;
    setHtmlAction({ id: report.report_id, download });
    setHtmlError(null);
    try {
      const html = await reportHtml(report.report_id, controller.signal);
      if (controller.signal.aborted) return;
      const filename = reportFilename(report.report_id);
      if (download) downloadHtml(html, filename);
      else setViewer({ report, html });
    } catch (error) {
      if (!controller.signal.aborted) setHtmlError(error);
    } finally {
      if (htmlRequest.current === controller) {
        htmlRequest.current = null;
        setHtmlAction(null);
      }
    }
  }

  return (
    <div className="reports-page">
      <header className="rp-header">
        <div>
          <span className="rp-eyebrow">
            <Activity size={16} /> TRỰC QUAN HÓA DỮ LIỆU DOANH NGHIỆP
          </span>
          <h1>Trung tâm Báo cáo Phân tích</h1>
          <p>Tạo, theo dõi và xem báo cáo theo kỳ trong phạm vi dữ liệu được cấp.</p>
        </div>
        <div className="rp-actions">
          <Button
            variant="secondary"
            busy={history.fetching}
            onClick={() => {
              void history.refresh();
            }}
          >
            <RefreshCw size={16} /> Làm mới
          </Button>
          <Button disabled={!allowedReportScopes(user!).length} onClick={openCreate}>
            <Play size={17} /> Tạo lượt chạy mới
          </Button>
        </div>
      </header>
      <div className="rp-overview">
        <div className="rp-summary">
          <div>
            <p>Báo cáo sẵn sàng</p>
            <span>
              <CheckCircle2 size={19} />
            </span>
          </div>
          <strong>{history.loading ? '—' : ready.length}</strong>
          <small>Trong danh sách đã tải</small>
        </div>
        <div className="rp-summary">
          <div>
            <p>Đang xử lý / chờ phản hồi</p>
            <span>
              <LoaderCircle size={19} />
            </span>
          </div>
          <strong>{history.loading ? '—' : processing.length}</strong>
          <small>Theo trạng thái của lượt báo cáo</small>
        </div>
        <div className="rp-summary">
          <div>
            <p>Danh sách cập nhật</p>
            <span>
              <Clock3 size={19} />
            </span>
          </div>
          <strong>{updatedTime}</strong>
          <small>
            {history.partial
              ? 'Một phần dữ liệu chưa tải được'
              : 'Lần lấy dữ liệu thành công gần nhất'}
          </small>
        </div>
        <div className="rp-summary">
          <div>
            <p>Phạm vi tài khoản</p>
            <span>
              <ShieldCheck size={19} />
            </span>
          </div>
          <strong>{scopeLabel(user!.region_scope)}</strong>
          <small>{roleLabel[user!.role]}</small>
        </div>
      </div>
      <section className="rp-advisory">
        <span className="rp-advisory-icon">
          <Lightbulb size={23} />
        </span>
        <div>
          <h2>{latest ? 'Báo cáo sẵn sàng gần nhất' : 'Bắt đầu từ kỳ báo cáo bạn cần'}</h2>
          <p>
            {latest
              ? `${latest.title} · ${latest.period}${latest.scope ? ` · ${scopeLabel(latest.scope)}` : ''}`
              : 'Chọn tháng, quý hoặc năm; theo dõi tiến trình rồi xem hoặc tải bản HTML khi hoàn tất.'}
          </p>
        </div>
        <Button
          variant="secondary"
          disabled={!latest && !allowedReportScopes(user!).length}
          onClick={() => (latest ? selectRun(latest.run.run_id) : openCreate())}
        >
          {latest ? 'Xem chi tiết' : 'Tạo báo cáo đầu tiên'}
        </Button>
      </section>

      <section className="rp-filter-panel" aria-label="Lọc danh sách báo cáo">
        <div className="rp-period-filters">
          <span>
            <CalendarRange size={16} /> Kỳ báo cáo:
          </span>
          {(
            [
              ['all', 'Tất cả'],
              ['month', 'Theo tháng'],
              ['week', 'Theo tuần'],
              ['quarter', 'Theo quý'],
              ['year', 'Theo năm'],
            ] as const
          ).map(([kind, label]) => (
            <button
              type="button"
              key={kind}
              aria-pressed={kindFilter === kind}
              className={kindFilter === kind ? 'active' : ''}
              onClick={() => setKindFilter(kind)}
            >
              {label}
            </button>
          ))}
        </div>
        <div className="rp-filter-controls">
          <select
            aria-label="Lọc phạm vi báo cáo"
            value={scopeFilter}
            onChange={(event) => setScopeFilter(event.target.value)}
          >
            <option value="any">Tất cả phạm vi</option>
            {allowedReportScopes(user!).map((scope) => (
              <option key={scope} value={scope}>
                {scopeLabel(scope)}
              </option>
            ))}
          </select>
          <select
            aria-label="Lọc trạng thái báo cáo"
            value={stateFilter}
            onChange={(event) => setStateFilter(event.target.value as 'all' | ReportState)}
          >
            <option value="all">Tất cả trạng thái</option>
            {Object.entries(reportStateLabels).map(([state, label]) => (
              <option key={state} value={state}>
                {label}
              </option>
            ))}
          </select>
          <label className="rp-search">
            <Search size={17} />
            <input
              aria-label="Tìm báo cáo hoặc người tạo"
              placeholder="Tìm báo cáo hoặc người tạo…"
              value={query}
              onChange={(event) => setQuery(event.target.value)}
            />
          </label>
          {filtered && (
            <Button
              variant="ghost"
              onClick={() => {
                setQuery('');
                setKindFilter('all');
                setScopeFilter('any');
                setStateFilter('all');
              }}
            >
              <X size={15} /> Xóa bộ lọc
            </Button>
          )}
        </div>
      </section>

      <section className="rp-list" aria-labelledby="rp-list-title">
        <div className="rp-list-heading">
          <div>
            <h2 id="rp-list-title">Báo cáo của bạn</h2>
            <p>Theo dõi mọi lượt báo cáo, kể cả đang xử lý, cần phản hồi hoặc chưa thành công.</p>
          </div>
          {history.fetching && (
            <span className="rp-fetching">
              <LoaderCircle size={15} className="animate-spin" /> Đang cập nhật
            </span>
          )}
        </div>
        <div ref={errorRef}>{htmlError != null && !viewer && <ErrorState error={htmlError} />}</div>
        {history.partial && (
          <div className="rp-list-notice">
            <Notice tone="warning">
              Một phần dữ liệu chưa tải được. Bạn vẫn có thể dùng các báo cáo hiện có.
              <Button
                variant="ghost"
                onClick={() => {
                  void history.refresh();
                }}
              >
                Thử lại
              </Button>
            </Notice>
          </div>
        )}
        {history.sessions.error && (
          <div className="rp-list-notice">
            <ErrorState
              error={history.sessions.error}
              retry={() => {
                void history.refresh();
              }}
            />
          </div>
        )}
        {history.loading ? (
          <Loading label="Đang tổng hợp danh sách báo cáo…" />
        ) : visible.length ? (
          <div className="rp-table-scroll">
            <table className="rp-table">
              <thead>
                <tr>
                  <th>Tên báo cáo phân tích</th>
                  <th>Phạm vi</th>
                  <th>Kỳ phân tích</th>
                  <th>Người tạo</th>
                  <th>Trạng thái</th>
                  <th className="rp-action-cell">Thao tác</th>
                </tr>
              </thead>
              <tbody>
                {visible.map((entry) => (
                  <tr
                    key={entry.run.run_id}
                    className={entry.run.run_id === runId ? 'rp-selected' : ''}
                  >
                    <td>
                      <div className="rp-report-name">
                        <span className="rp-file-icon">
                          <FileText size={20} />
                        </span>
                        <div>
                          <strong>{entry.title}</strong>
                          <small>
                            {Number.isFinite(Date.parse(entry.createdAt || ''))
                              ? formatDate(entry.createdAt)
                              : 'Chưa có thời gian tạo'}
                          </small>
                        </div>
                      </div>
                    </td>
                    <td>
                      <Badge>{entry.scope ? scopeLabel(entry.scope) : 'Chưa cung cấp'}</Badge>
                    </td>
                    <td>
                      <strong>{entry.period}</strong>
                    </td>
                    <td>
                      <div className="rp-creator">
                        <span aria-hidden="true">
                          {entry.creator
                            .split(/\s+/)
                            .slice(-2)
                            .map((word) => word.charAt(0))
                            .join('')}
                        </span>
                        <span>{entry.creator}</span>
                      </div>
                    </td>
                    <td>
                      <Badge
                        tone={
                          entry.state === 'ready'
                            ? 'success'
                            : entry.state === 'failed'
                              ? 'error'
                              : entry.state === 'processing'
                                ? 'primary'
                                : 'warning'
                        }
                      >
                        {reportStateLabels[entry.state]}
                      </Badge>
                    </td>
                    <td className="rp-action-cell">
                      <div className="rp-row-actions">
                        <Button
                          variant="ghost"
                          aria-label={`Chi tiết ${entry.title}`}
                          onClick={() => selectRun(entry.run.run_id)}
                        >
                          <FileSearch size={15} />
                          <span>
                            {entry.state === 'processing' || entry.state === 'waiting'
                              ? 'Tiến trình'
                              : 'Chi tiết'}
                          </span>
                        </Button>
                        <Button
                          variant="secondary"
                          disabled={
                            entry.state !== 'ready' || htmlAction?.id === entry.report?.report_id
                          }
                          busy={
                            !!htmlAction &&
                            htmlAction.id === entry.report?.report_id &&
                            !htmlAction.download
                          }
                          aria-label={`Xem HTML ${entry.title}`}
                          onClick={() => {
                            if (entry.report) void openHtml(entry.report);
                          }}
                        >
                          <Eye size={15} /> Xem
                        </Button>
                        <Button
                          variant="ghost"
                          className="rp-download"
                          disabled={
                            entry.state !== 'ready' || htmlAction?.id === entry.report?.report_id
                          }
                          busy={
                            htmlAction?.id === entry.report?.report_id && !!htmlAction?.download
                          }
                          aria-label={`Tải HTML ${entry.title}`}
                          onClick={() => {
                            if (entry.report) void openHtml(entry.report, true);
                          }}
                        >
                          <Download size={15} /> Tải HTML
                        </Button>
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : (
          <Empty
            title={
              filtered ? 'Không tìm thấy báo cáo phù hợp' : 'Chưa có báo cáo trong danh sách đã tải'
            }
            description={
              filtered
                ? 'Điều chỉnh kỳ, phạm vi, trạng thái hoặc từ khóa tìm kiếm.'
                : 'Tạo lượt chạy mới hoặc tải thêm báo cáo để tiếp tục.'
            }
            action={
              !filtered ? (
                <Button disabled={!allowedReportScopes(user!).length} onClick={openCreate}>
                  <Play size={15} /> Tạo báo cáo
                </Button>
              ) : undefined
            }
          />
        )}
        <div className="rp-list-footer">
          <span>
            Hiển thị {visible.length} / {history.entries.length} báo cáo đã tải.
            {history.sessions.hasNextPage ? ' Còn dữ liệu chưa tải.' : ''}
          </span>
          {history.sessions.hasNextPage && (
            <Button
              variant="secondary"
              busy={history.sessions.isFetchingNextPage}
              onClick={() => {
                void history.sessions.fetchNextPage();
              }}
            >
              Tải thêm báo cáo
            </Button>
          )}
        </div>
      </section>

      {runId && (
        <section ref={detailRef} className="rp-detail-panel" aria-label="Chi tiết báo cáo đã chọn">
          {run.isPending ? (
            <Loading label="Đang tải chi tiết lượt báo cáo…" />
          ) : run.error ? (
            <ErrorState
              error={run.error}
              retry={() => {
                void run.refetch();
              }}
            />
          ) : wrongRun ? (
            <Notice tone="warning">
              Lượt này không phải báo cáo kinh doanh. Hãy chọn một báo cáo trong danh sách.
            </Notice>
          ) : run.data ? (
            <ReportDetails
              run={run.data}
              events={run.events}
              connection={run.connection}
              busy={!!htmlAction}
              onOpenHtml={(report, download) => {
                void openHtml(report, download);
              }}
              onClose={() => setParams({})}
            />
          ) : null}
        </section>
      )}
      {create && (
        <ReportCreateDialog
          user={user!}
          selection={selection}
          onChange={(value) => {
            setSelection(value);
            setCreateError(null);
          }}
          onSubmit={() => {
            void generate();
          }}
          busy={creating}
          error={createError}
          onClose={() => {
            if (!creating) setCreate(false);
          }}
        />
      )}
      {viewer && (
        <Modal
          title={viewer.report.title || 'Xem báo cáo HTML'}
          wide
          drawer
          onClose={() => {
            cancelHtml();
            setViewer(null);
            setHtmlError(null);
          }}
        >
          <div className="rp-viewer-meta">
            <Badge>HTML</Badge>
            <span>
              {viewer.report.period || 'Theo yêu cầu'}
              {viewer.report.requested_scope
                ? ` · ${scopeLabel(viewer.report.requested_scope)}`
                : ''}
            </span>
          </div>
          {htmlError != null && <ErrorState error={htmlError} />}
          <iframe
            title="Xem trước báo cáo HTML"
            sandbox=""
            referrerPolicy="no-referrer"
            srcDoc={viewer.html}
            className="report-frame"
          />
          <div className="dialog-footer">
            <Button
              variant="secondary"
              onClick={() => {
                cancelHtml();
                setViewer(null);
                setHtmlError(null);
              }}
            >
              Đóng
            </Button>
            <Button
              busy={htmlAction?.id === viewer.report.report_id}
              onClick={() => {
                void openHtml(viewer.report, true);
              }}
            >
              <Download size={16} /> Tải HTML
            </Button>
          </div>
        </Modal>
      )}
    </div>
  );
}
