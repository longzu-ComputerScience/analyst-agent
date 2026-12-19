import { useRef, useState, type FormEvent } from 'react';
import type { Session } from '../../api/contracts';
import { api } from '../../api/endpoints';
import { Button, ErrorState, Modal } from '../../components/ui';

export function SessionActionDialog({
  session,
  kind,
  onClose,
  onSaved,
  onDeleted,
}: {
  session: Session;
  kind: 'rename' | 'delete';
  onClose: () => void;
  onSaved: () => Promise<void>;
  onDeleted: () => Promise<void>;
}) {
  const [title, setTitle] = useState(session.title);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const pending = useRef(false);

  async function submit(event: FormEvent) {
    event.preventDefault();
    if (pending.current) return;
    if (kind === 'rename' && (!title.trim() || title.trim().length > 120)) {
      setError(new Error('Tên cuộc trò chuyện phải có từ 1 đến 120 ký tự.'));
      return;
    }
    pending.current = true;
    setBusy(true);
    setError(null);
    try {
      if (kind === 'rename') {
        await api.updateSession(session.session_id, { title: title.trim() });
        await onSaved();
      } else {
        await api.deleteSession(session.session_id);
        await onDeleted();
      }
      onClose();
    } catch (cause) {
      setError(cause);
    } finally {
      pending.current = false;
      setBusy(false);
    }
  }

  return (
    <Modal
      title={kind === 'rename' ? 'Đổi tên cuộc trò chuyện' : 'Xóa cuộc trò chuyện?'}
      onClose={() => {
        if (!pending.current) onClose();
      }}
    >
      <form onSubmit={submit} className="space-y-4" aria-busy={busy}>
        {kind === 'rename' ? (
          <label className="field">
            Tên cuộc trò chuyện
            <input
              autoFocus
              value={title}
              onChange={(event) => setTitle(event.target.value)}
              maxLength={120}
              required
              disabled={busy}
            />
          </label>
        ) : (
          <p>
            Cuộc trò chuyện “{session.title}” và các kết quả trong cuộc trò chuyện sẽ bị xóa khỏi
            lịch sử.
          </p>
        )}
        {error != null && <ErrorState error={error} />}
        <div className="dialog-footer">
          <Button type="button" variant="secondary" disabled={busy} onClick={onClose}>
            Hủy
          </Button>
          <Button
            type="submit"
            variant={kind === 'delete' ? 'danger' : 'primary'}
            busy={busy}
            disabled={kind === 'rename' && !title.trim()}
          >
            {kind === 'rename' ? 'Lưu tên' : 'Xóa cuộc trò chuyện'}
          </Button>
        </div>
      </form>
    </Modal>
  );
}
