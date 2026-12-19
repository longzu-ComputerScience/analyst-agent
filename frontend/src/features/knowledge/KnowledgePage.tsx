import { useState } from 'react';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { BookOpen, CheckCircle2, Pencil } from 'lucide-react';
import { api } from '../../api/endpoints';
import type { KnowledgeDocument } from '../../api/contracts';
import { KnowledgeSelect, sourceStatusLabels } from './KnowledgeFields';
import { KnowledgeHistoryPanel } from './KnowledgeHistory';
import { useAuth } from '../../app/auth';
import {
  Badge,
  Button,
  Empty,
  ErrorState,
  Loading,
  Modal,
  Notice,
  PageHeader,
  SearchBox,
  Stat,
  formatDate,
} from '../../components/ui';

const labels: Record<KnowledgeDocument['doc_type'], string> = {
  table: 'Bảng dữ liệu',
  column: 'Cột dữ liệu',
  metric: 'Định nghĩa chỉ số',
  join_rule: 'Quy tắc join',
  example: 'Ví dụ truy vấn',
  event: 'Sự kiện kinh doanh',
  other: 'Tài liệu khác',
};
const regions: Record<string, string> = { BAC: 'Miền Bắc', TRUNG: 'Miền Trung', NAM: 'Miền Nam' };
const eventTypes: Record<string, string> = {
  operation: 'Vận hành',
  promotion: 'Khuyến mãi',
  logistics: 'Giao vận',
  holiday: 'Ngày lễ',
};

function pending(doc: KnowledgeDocument) {
  return [doc.index_state, doc.activation_state].some((state) => state === 'queued' || state === 'claimed');
}

function canEdit(doc: KnowledgeDocument) {
  return doc.doc_type !== 'table' && doc.doc_type !== 'column';
}

function formatEventDay(day: string) {
  return day.split('-').reverse().join('/');
}

export function KnowledgePage() {
  const { user } = useAuth();
  const client = useQueryClient();
  const [search, setSearch] = useState('');
  const [type, setType] = useState('all');
  const [showEvents, setShowEvents] = useState(false);
  const [sort, setSort] = useState('updated');
  const [editor, setEditor] = useState<KnowledgeDocument | null>(null);
  const [draft, setDraft] = useState<KnowledgeDocument | null>(null);
  const [baseContent, setBaseContent] = useState('');
  const [review, setReview] = useState(false);
  const [showHistory, setShowHistory] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const knowledgeKey = ['knowledge', user!.id];
  const q = useQuery({
    queryKey: knowledgeKey,
    queryFn: ({ signal }) => api.documents(signal),
    retry: false,
    refetchInterval: (query) => (query.state.data?.some(pending) ? 2000 : false),
  });
  const events = useQuery({
    queryKey: ['knowledge-events', user!.id],
    queryFn: ({ signal }) => api.knowledgeEvents(signal),
    retry: false,
  });

  function open(doc: KnowledgeDocument) {
    setEditor(doc);
    setDraft(null);
    setShowHistory(false);
    setReview(false);
    setError(null);
  }

  async function save() {
    if (!editor || !draft) return;
    setBusy(true);
    setError(null);
    try {
      const { title, content, doc_type, citation_ref, aliases, status } = draft;
      await api.updateDocument(editor.id, {
        title: title.trim(),
        content: content.trim(),
        doc_type,
        version: editor.version,
        base_document_id: draft.id !== editor.id ? draft.id : undefined,
        citation_ref,
        aliases: [...new Set(aliases.map((alias) => alias.trim()).filter(Boolean))],
        status,
      });
      setEditor(null);
      await client.invalidateQueries({ queryKey: knowledgeKey });
    } catch (e) {
      setError(e);
      void client.invalidateQueries({ queryKey: knowledgeKey });
    } finally {
      setBusy(false);
    }
  }

  async function retryIndex(id: string) {
    setBusy(true);
    setError(null);
    try {
      await api.retryKnowledgeIndex(id);
    } catch (e) {
      setError(e);
    } finally {
      await client.invalidateQueries({ queryKey: knowledgeKey });
      setBusy(false);
    }
  }

  const documents = q.data ?? [];
  const counts = Object.entries(labels).map(([key, label]) => ({
    key, label, count: documents.filter((doc) => doc.doc_type === key).length,
  })).filter((item) => item.key !== 'event' && item.count > 0);
  const selectedType = counts.some((item) => item.key === type) ? type : 'all';
  const liveEditor = documents.find((doc) => doc.id === editor?.id) ?? editor;
  const editable = liveEditor !== null && canEdit(liveEditor);
  const synced = documents.filter((doc) => doc.indexed_version === doc.version).length;
  const term = search.trim().toLowerCase();
  const filtered = documents
    .filter(
      (doc) =>
        (selectedType === 'all' || doc.doc_type === selectedType) &&
        [doc.title, doc.content, doc.citation_ref].some((value) =>
          value.toLowerCase().includes(term),
        ),
    )
    .sort((a, b) =>
      sort === 'name'
        ? a.title.localeCompare(b.title, 'vi')
        : (b.updated_at || '').localeCompare(a.updated_at || ''),
    );
  const eventRows = (events.data ?? [])
    .filter((event) =>
      [event.title, event.content, event.event_id, regions[event.region_id ?? ''] ?? ''].some(
        (value) => value.toLowerCase().includes(term),
      ),
    )
    .sort((a, b) =>
      sort === 'name'
        ? a.title.localeCompare(b.title, 'vi')
        : b.event_date.localeCompare(a.event_date),
    );
  const currentQuery = showEvents ? events : q;

  return (
    <>
      <PageHeader
        eyebrow="NGỮ CẢNH & DỮ LIỆU THAM CHIẾU"
        title="Kho tri thức & quy chuẩn nghiệp vụ"
        description="Tra cứu bảng, cột và nhật ký sự kiện. Cập nhật định nghĩa chỉ số và quy tắc join."
      />
      <div className="stats-grid mb-5">
        <Stat
          label="Tổng mục trong kho"
          value={q.data && events.data ? documents.length + events.data.length : '—'}
          hint={`${q.data ? documents.length : '—'} tài liệu · ${events.data?.length ?? '—'} sự kiện`}
          icon={<BookOpen size={21} />}
        />
        {showEvents ? <Stat label="Sự kiện đã đồng bộ" value={events.data?.filter((event) => event.indexed).length ?? '—'} /> : <><Stat
          label="Đã đồng bộ phiên bản"
          value={q.data ? synced : '—'}
          icon={<CheckCircle2 size={21} />}
        />
        <Stat label="Cần đồng bộ" value={q.data ? documents.filter((doc) =>
          doc.indexed_version !== doc.version && doc.activation_state !== 'succeeded').length : '—'} /></>}
      </div>
      {error != null && !editor && <ErrorState error={error} />}
      <section className="card">
        <div className="filter-chips" aria-label="Nguồn tri thức">
          <button type="button" className={!showEvents ? 'active' : ''} aria-pressed={!showEvents}
            onClick={() => { setShowEvents(false); setSearch(''); }}>Tài liệu tri thức ({q.data?.length ?? '—'})</button>
          <button type="button" className={showEvents ? 'active' : ''} aria-pressed={showEvents}
            onClick={() => { setShowEvents(true); setSearch(''); }}>Sự kiện kinh doanh ({events.data?.length ?? '—'})</button>
        </div>
        <div className="filter-bar">
          <SearchBox
            value={search}
            onChange={setSearch}
            placeholder={showEvents ? 'Tìm sự kiện kinh doanh' : 'Tìm tài liệu tri thức'}
          />
          <select aria-label="Sắp xếp" value={sort} onChange={(e) => setSort(e.target.value)}>
            <option value="updated">{showEvents ? 'Ngày sự kiện mới nhất' : 'Mới cập nhật'}</option>
            <option value="name">Tên A–Z</option>
          </select>
        </div>
        {!showEvents && <div className="filter-chips">
          <button className={selectedType === 'all' ? 'active' : ''} onClick={() => setType('all')}>
            Tất cả ({q.data?.length ?? '—'})
          </button>
          {counts.map(({ key, label, count }) => (
            <button key={key} className={selectedType === key ? 'active' : ''} onClick={() => setType(key)}>
              {label} ({count})
            </button>
          ))}
        </div>}
        {currentQuery.isPending ? (
          <Loading />
        ) : currentQuery.error ? (
          <div className="p-5">
            <ErrorState
              error={currentQuery.error}
              retry={() => {
                void currentQuery.refetch();
              }}
            />
          </div>
        ) : showEvents ? (
          eventRows.length ? (
            <div className="table-scroll">
              <table>
                <thead>
                  <tr>
                    <th>Sự kiện</th>
                    <th>Ngày</th>
                    <th>Vùng</th>
                    <th>Loại</th>
                    <th>Trạng thái lập chỉ mục</th>
                  </tr>
                </thead>
                <tbody>
                  {eventRows.map((event) => (
                    <tr key={event.event_id}>
                      <td>
                        <strong>{event.title}</strong>
                        <small className="block mt-1">{event.citation_ref}</small>
                        {event.content !== event.title && (
                          <details className="mt-1">
                            <summary>Chi tiết</summary>
                            <p className="whitespace-pre-wrap">
                              {event.content.slice(event.title.length).trim()}
                            </p>
                          </details>
                        )}
                      </td>
                      <td>{formatEventDay(event.event_date)}</td>
                      <td>
                        {event.region_id
                          ? (regions[event.region_id] ?? event.region_id)
                          : 'Toàn quốc'}
                      </td>
                      <td>{eventTypes[event.event_type] ?? event.event_type}</td>
                      <td>
                        <Badge tone={event.indexed ? 'success' : 'warning'}>
                          {event.indexed ? 'Đã đồng bộ' : 'Cần đồng bộ'}
                        </Badge>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          ) : (
            <Empty title="Không tìm thấy sự kiện" description="Thử thay đổi từ khóa tìm kiếm." />
          )
        ) : filtered.length ? (
          <div className="table-scroll">
            <table>
              <thead>
                <tr>
                  <th>Tài liệu & danh mục</th>
                  <th>Phiên bản</th>
                  <th>Ngày cập nhật</th>
                  <th>Trạng thái lập chỉ mục</th>
                  <th>Thao tác</th>
                </tr>
              </thead>
              <tbody>
                {filtered.map((doc) => {
                  const synced = doc.indexed_version === doc.version;
                  const failed = doc.index_state === 'failed';
                  const switching = doc.activation_state === 'queued' || doc.activation_state === 'claimed';
                  const activationFailed = doc.activation_state === 'failed' || doc.activation_state === 'cancelled';
                  const state = switching ? `Đang chuyển sang v${doc.activation_version}`
                    : activationFailed ? `Chuyển sang v${doc.activation_version} không hoàn tất`
                    : synced ? 'Đã đồng bộ'
                    : doc.activation_state === 'succeeded' && doc.indexed_version === String(doc.activation_version)
                      ? 'Đang dùng bản cũ theo lựa chọn'
                    : failed
                      ? 'Lập chỉ mục lỗi'
                      : pending(doc)
                        ? 'Đang chờ lập chỉ mục'
                        : 'Cần đồng bộ';
                  return (
                    <tr key={doc.id}>
                      <td>
                        <div className="document-title">
                          <span className="document-icon">
                            <BookOpen size={20} />
                          </span>
                          <div>
                            <strong>{doc.title}</strong>
                            <small className="block mt-1">{labels[doc.doc_type]}</small>
                          </div>
                        </div>
                      </td>
                      <td>
                        <span>Bản mới nhất: v{doc.version}</span>
                        <small className="block mt-1">
                          Đang dùng: {doc.indexed_version ? `v${doc.indexed_version}` : '—'}
                        </small>
                      </td>
                      <td>{formatDate(doc.updated_at)}</td>
                      <td>
                        <Badge tone={failed || activationFailed ? 'error' : synced && !switching ? 'success' : 'warning'}>
                          {state}
                        </Badge>
                      </td>
                      <td>
                        <Button variant="ghost" onClick={() => open(doc)}>
                          {canEdit(doc) && !pending(doc) ? 'Xem / Sửa' : 'Xem'}
                        </Button>
                        {failed && (
                          <Button
                            variant="ghost"
                            disabled={busy}
                            onClick={() => {
                              void retryIndex(doc.id);
                            }}
                          >
                            Thử lại lập chỉ mục
                          </Button>
                        )}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        ) : (
          <Empty
            title="Không tìm thấy tài liệu"
            description="Thử thay đổi từ khóa hoặc loại tài liệu."
          />
        )}
      </section>
      {editor && (
        <Modal
          title={review ? 'Xác nhận cập nhật định nghĩa' : 'Chi tiết tài liệu'}
          wide
          onClose={() => {
            if (!busy) setEditor(null);
          }}
        >
          {!draft && <div className="filter-chips" aria-label="Chi tiết tài liệu">
            <button className={!showHistory ? 'active' : ''} onClick={() => setShowHistory(false)}>Chi tiết</button>
            <button className={showHistory ? 'active' : ''} onClick={() => setShowHistory(true)}>Lịch sử phiên bản</button>
          </div>}
          {showHistory && liveEditor ? <KnowledgeHistoryPanel document={liveEditor} userId={user!.id}
            refresh={() => client.invalidateQueries({ queryKey: knowledgeKey })}
            onEdit={editable ? (version) => {
              if (liveEditor.version !== editor.version) return;
              setBaseContent(version.content);
              setDraft(version);
              setShowHistory(false);
            } : undefined} /> : <form
            className="space-y-4"
            onSubmit={(e) => {
              e.preventDefault();
              if (review) void save();
              else if (draft) setReview(true);
            }}
          >
            <Notice>
              Bản đang dùng: {liveEditor?.indexed_version ? `v${liveEditor.indexed_version}` : 'chưa có'}.
              Bản mới nhất: v{editor.version}.
              {draft && ` Bản dùng làm gốc sửa: v${draft.version}.`}
            </Notice>
            <label className="field">
              Tên tài liệu
              <input
                required
                maxLength={200}
                disabled={!draft || review}
                value={(draft ?? editor).title}
                onChange={(e) => draft && setDraft({ ...draft, title: e.target.value })}
              />
            </label>
            <div className="grid gap-4 sm:grid-cols-2">
              <label className="field">
                Loại tài liệu
                <input disabled value={labels[editor.doc_type]} />
              </label>
              <label className="field">
                Mã trích dẫn
                <input disabled value={editor.citation_ref} />
              </label>
            </div>
            <label className="field">
              Tên gọi khác (phân cách bằng dấu phẩy)
              <input
                maxLength={2000}
                disabled={!draft || review}
                value={(draft ?? editor).aliases.join(',')}
                onChange={(e) =>
                  draft && setDraft({ ...draft, aliases: e.target.value.split(',') })
                }
              />
            </label>
            <label className="field">
              Trạng thái nguồn
              <KnowledgeSelect
                disabled={!draft || review}
                value={(draft ?? editor).status}
                onChange={(e) =>
                  draft &&
                  setDraft({ ...draft, status: e.target.value as KnowledgeDocument['status'] })
                }
              >
                {Object.entries(sourceStatusLabels).map(([status, label]) => (
                  <option key={status} value={status}>{label}</option>
                ))}
              </KnowledgeSelect>
            </label>
            {review && draft && (
              <label className="field">
                Nội dung trước khi sửa
                <textarea rows={5} readOnly value={draft.id === editor.id ? editor.content : baseContent} />
              </label>
            )}
            <label className="field">
              {review ? 'Nội dung sau khi sửa' : 'Nội dung'}
              <textarea
                rows={10}
                required
                maxLength={100000}
                disabled={!draft || review}
                value={(draft ?? editor).content}
                onChange={(e) => draft && setDraft({ ...draft, content: e.target.value })}
              />
            </label>
            {draft && !review && (
              <label className="text-sm text-secondary block">
                Nhập nội dung từ tệp văn bản (.txt, .md)
                <input
                  type="file"
                  accept=".txt,.md,text/plain,text/markdown"
                  className="mt-2"
                  onChange={async (e) => {
                    const file = e.target.files?.[0];
                    if (!file) return;
                    if (file.size > 100000) {
                      setError(new Error('Tệp văn bản tối đa 100 KB.'));
                      return;
                    }
                    try {
                      const content = await file.text();
                      setDraft((current) =>
                        current?.id === draft.id ? { ...current, content } : current,
                      );
                    } catch (e) {
                      setError(e);
                    }
                  }}
                />
              </label>
            )}
            {error != null && <ErrorState error={error} />}
            <div className="dialog-footer">
              <Button variant="ghost" type="button" disabled={busy} onClick={() => setEditor(null)}>
                Đóng
              </Button>
              {review && (
                <Button
                  variant="secondary"
                  type="button"
                  disabled={busy}
                  onClick={() => setReview(false)}
                >
                  Quay lại sửa
                </Button>
              )}
              {draft ? (
                <Button
                  type="submit"
                  busy={busy}
                  disabled={!draft.title.trim() || !draft.content.trim()}
                >
                  {review ? 'Lưu và lập chỉ mục' : 'Xem lại thay đổi'}
                </Button>
              ) : (
                editable && !pending(liveEditor ?? editor) && (
                  <Button
                    type="button"
                    onClick={(event) => {
                      // React can reuse this button as the submit button after entering edit mode.
                      event.preventDefault();
                      setBaseContent(editor.content);
                      setDraft({ ...editor });
                    }}
                  >
                    <Pencil size={16} />
                    Cập nhật
                  </Button>
                )
              )}
            </div>
          </form>}
        </Modal>
      )}
    </>
  );
}
