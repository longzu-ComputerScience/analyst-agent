import { useState, type ReactNode } from 'react';
import { useQuery } from '@tanstack/react-query';
import { api } from '../../api/endpoints';
import type { KnowledgeDocument, KnowledgeVersion } from '../../api/contracts';
import { Badge, Button, ErrorState, Loading, Notice, formatDate } from '../../components/ui';
import { KnowledgeSelect, sourceStatusLabels } from './KnowledgeFields';

const states: Record<string, string> = {
  queued: 'Đang chờ', claimed: 'Đang xử lý', succeeded: 'Đã công bố',
  failed: 'Thất bại', cancelled: 'Đã hủy',
};

function encodingDamaged(version: KnowledgeVersion) {
  return version.status === 'wontfix' &&
    /[\p{L}]\?[\p{L}]|\?{2,}|\uFFFD/u.test([version.title, ...version.aliases, version.content].join('\n'));
}

function VersionContent({ version, comparison, children }: {
  version: KnowledgeVersion;
  comparison?: KnowledgeVersion;
  children: ReactNode;
}) {
  const damaged = encodingDamaged(version);
  const lines = version.content.split('\n');
  const other = comparison && !encodingDamaged(comparison) ? comparison.content.split('\n') : lines;
  let start = 0;
  let end = 0;
  const commonLength = Math.min(lines.length, other.length);
  while (start < commonLength && lines[start] === other[start]) start++;
  while (end < commonLength - start && lines[lines.length - 1 - end] === other[other.length - 1 - end]) end++;
  return (
    <section className="card min-w-0 p-4 space-y-3">
      <div className="flex flex-wrap items-start justify-between gap-2">
        <strong>v{version.version} · {damaged ? 'Nội dung lỗi mã hóa' : version.title}</strong>
        {version.active && <Badge tone="success">Đang dùng</Badge>}
      </div>
      <p>Trạng thái nguồn <Badge>{sourceStatusLabels[version.status]}</Badge></p>
      {version.based_on_version && <Badge>Sửa từ v{version.based_on_version}</Badge>}
      {!damaged && <p>Tên gọi khác {version.aliases.join(', ') || '—'}</p>}
      {children}
      {damaged ? (
        <details>
          <summary className="cursor-pointer text-sm text-secondary">Xem bản gốc bị lỗi</summary>
          <div className="mt-3 space-y-2">
            <strong>{version.title}</strong>
            <p>Tên gọi khác {version.aliases.join(', ') || '—'}</p>
            <pre className="whitespace-pre-wrap break-words">{version.content}</pre>
          </div>
        </details>
      ) : <pre className="whitespace-pre-wrap break-words">{lines.map((line, index) =>
        index >= start && index < lines.length - end ? (
          <mark key={index} className="bg-amber-100 text-current">{line}{index < lines.length - 1 && '\n'}</mark>
        ) : `${line}${index < lines.length - 1 ? '\n' : ''}`,
      )}</pre>}
    </section>
  );
}

export function KnowledgeHistoryPanel({ document, userId, onEdit, refresh }: {
  document: KnowledgeDocument;
  userId: string;
  onEdit?: (version: KnowledgeVersion) => void;
  refresh: () => Promise<unknown>;
}) {
  const [selectedId, setSelectedId] = useState('');
  const [compareId, setCompareId] = useState<string | null>(null);
  const [activation, setActivation] = useState<{
    id: string;
    latestVersion: number;
    activeVersion: number | null;
  } | null>(null);
  const [reason, setReason] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const query = useQuery({
    queryKey: ['knowledge-history', userId, document.id],
    queryFn: ({ signal }) => api.knowledgeHistory(document.id, signal),
    retry: false,
    refetchInterval: (query) => query.state.data?.activations.some(
      (action) => action.state === 'queued' || action.state === 'claimed',
    ) ? 2000 : false,
  });
  if (query.isPending) return <Loading />;
  if (query.error) return <ErrorState error={query.error} retry={() => void query.refetch()} />;
  const { versions, activations } = query.data!;
  const latest = versions[0];
  if (!latest) return <Notice>Chưa có phiên bản.</Notice>;
  const active = versions.find((version) => version.active);
  const selected = versions.find((version) => version.id === selectedId) || active || latest;
  const defaultComparison = selected.id === latest.id ? versions[1]?.id : latest.id;
  const comparison = versions.find((version) => version.id !== selected.id && version.id === (compareId ?? defaultComparison));
  const pending = ['queued', 'claimed'].includes(document.index_state || '') || activations.some(
    (action) => action.state === 'queued' || action.state === 'claimed',
  );

  function cancelActivation() {
    setActivation(null);
    setReason('');
  }

  async function activate() {
    if (!activation || !reason.trim()) return;
    setBusy(true);
    setError(null);
    try {
      await api.activateKnowledgeVersion(activation.id, {
        latest_version: activation.latestVersion, active_version: activation.activeVersion,
        reason: reason.trim(),
      });
      cancelActivation();
    } catch (cause) {
      setError(cause);
      cancelActivation();
    } finally {
      await Promise.allSettled([refresh(), query.refetch()]);
      setBusy(false);
    }
  }

  function actionsFor(version: KnowledgeVersion) {
    if (!onEdit) return null;
    if (version.active) {
      return version.id !== latest.id && (
        <Button variant="secondary" disabled={pending || busy} onClick={() => onEdit(version)}>
          Sửa từ bản đang dùng v{version.version}
        </Button>
      );
    }
    if (version.status === 'wontfix') {
      return <p className="text-sm text-secondary">
        {encodingDamaged(version)
          ? 'Bản này bị lỗi mã hóa khi nạp và chỉ được giữ để đối chiếu.'
          : 'Bản này được đánh dấu Không áp dụng nên không thể dùng lại.'}
      </p>;
    }
    if (!version.was_published) {
      return <p className="text-sm text-secondary">Bản này cần được công bố trước khi có thể dùng lại.</p>;
    }
    if (activation?.id === version.id) {
      return (
        <div className="rounded-lg border border-surface-high p-3 space-y-3">
          <Notice>Bản mới nhất vẫn là v{activation.latestVersion}. Agent sẽ dùng v{version.version} sau khi công bố.</Notice>
          <label className="field">Lý do chuyển phiên bản
            <textarea maxLength={500} value={reason} disabled={busy} onChange={(event) => setReason(event.target.value)} />
          </label>
          <div className="flex flex-wrap gap-2">
            <Button variant="ghost" disabled={busy} onClick={cancelActivation}>Hủy</Button>
            <Button busy={busy} disabled={pending || !reason.trim()} onClick={() => void activate()}>
              Xác nhận dùng lại
            </Button>
          </div>
        </div>
      );
    }
    return <Button disabled={pending || busy} onClick={() => {
      setSelectedId(selected.id);
      setReason('');
      setError(null);
      setActivation({ id: version.id, latestVersion: Number(latest.version), activeVersion: active ? Number(active.version) : null });
    }}>Dùng lại v{version.version}</Button>;
  }

  return (
    <div className="space-y-4">
      <div className="grid gap-3 sm:grid-cols-2">
        <label className="field">Xem phiên bản
          <KnowledgeSelect aria-label="Xem phiên bản" value={selected.id} disabled={busy} onChange={(event) => {
            setSelectedId(event.target.value);
            setCompareId(null);
            cancelActivation();
          }}>
            {versions.map((version) => <option key={version.id} value={version.id}>
              v{version.version}{version.id === latest.id ? ' · Mới nhất' : ''}
              {version.active ? ' · Đang dùng' : ''}
              {version.status === 'wontfix' ? ' · Không áp dụng' : ''} · {formatDate(version.created_at)}
            </option>)}
          </KnowledgeSelect>
        </label>
        <label className="field">So sánh với
          <KnowledgeSelect aria-label="So sánh với" value={comparison?.id ?? ''} disabled={busy} onChange={(event) => {
            setCompareId(event.target.value);
            cancelActivation();
          }}>
            <option value="">Chỉ xem phiên bản đã chọn</option>
            {versions.filter((version) => version.id !== selected.id).map((version) =>
              <option key={version.id} value={version.id}>
                v{version.version}{version.status === 'wontfix' ? ' · Không áp dụng' : ''}
              </option>)}
          </KnowledgeSelect>
        </label>
      </div>
      {error != null && <ErrorState error={error} />}
      <div className={comparison ? 'grid gap-3 sm:grid-cols-2' : ''}>
        <VersionContent version={selected} comparison={comparison}>{actionsFor(selected)}</VersionContent>
        {comparison && <VersionContent version={comparison} comparison={selected}>{actionsFor(comparison)}</VersionContent>}
      </div>
      {versions.length === 1 && <Notice>Tài liệu hiện có một phiên bản.</Notice>}
      {comparison && selected.content === comparison.content && <Notice>Hai bản có cùng nội dung văn bản.</Notice>}
      {!!activations.length && <section className="space-y-2">
        <h3 className="font-semibold">Nhật ký chuyển phiên bản</h3>
        {activations.map((action, index) => <div key={`${action.created_at}-${index}`} className="card p-3">
          <strong>{action.active_version ? `v${action.active_version}` : 'Chưa có bản dùng'} → v{action.target_version}</strong>
          <span className="ml-2"><Badge>{states[action.state] || action.state}</Badge></span>
          <p>{action.reason}</p>
          <small>{formatDate(action.created_at)} · {action.actor_name || action.actor_id}</small>
        </div>)}
      </section>}
    </div>
  );
}
