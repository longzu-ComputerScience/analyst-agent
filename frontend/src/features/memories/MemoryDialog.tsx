import { useState } from 'react';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { Pencil, Trash2 } from 'lucide-react';
import { api } from '../../api/endpoints';
import type { Memory } from '../../api/contracts';
import { useAuth } from '../../app/auth';
import { Button, Empty, ErrorState, Loading, Modal, Notice, formatDate } from '../../components/ui';

const fields: Record<
  string,
  { title: string; description: string; options: { value: string; label: string }[] }
> = {
  display_unit: {
    title: 'Đơn vị hiển thị tiền',
    description:
      'Mặc định cho các lần phân tích sau nếu bạn không chọn đơn vị khác. Chỉ áp dụng cho số tiền; số liệu gốc được giữ nguyên.',
    options: [
      { value: 'vnd', label: 'Đồng' },
      { value: 'million_vnd', label: 'Triệu đồng' },
    ],
  },
  default_region: {
    title: 'Miền phân tích mặc định',
    description:
      'Áp dụng cho phân tích mới khi bạn chưa chọn miền, trong phạm vi dữ liệu được cấp.',
    options: [
      { value: 'north', label: 'Miền Bắc' },
      { value: 'central', label: 'Miền Trung' },
      { value: 'south', label: 'Miền Nam' },
    ],
  },
  calendar_convention: {
    title: 'Quy ước thời gian',
    description: 'Dùng để hiểu các kỳ tương đối như “quý trước”.',
    options: [{ value: 'calendar_quarter', label: 'Quý dương lịch' }],
  },
  response_tone: {
    title: 'Giọng văn',
    description:
      'Giọng văn mặc định khi AI diễn đạt câu trả lời; yêu cầu ở lượt hiện tại được ưu tiên.',
    options: [
      { value: 'friendly', label: 'Thân thiện' },
      { value: 'formal', label: 'Trang trọng' },
      { value: 'neutral', label: 'Trung tính' },
    ],
  },
  response_length: {
    title: 'Độ dài câu trả lời',
    description: 'Mức độ diễn giải mặc định. Phần bằng chứng và số liệu bắt buộc vẫn được giữ.',
    options: [
      { value: 'concise', label: 'Ngắn gọn' },
      { value: 'balanced', label: 'Vừa phải' },
      { value: 'detailed', label: 'Chi tiết' },
    ],
  },
  response_language: {
    title: 'Ngôn ngữ trả lời',
    description: 'Áp dụng cho lời văn của AI; không thay đổi dữ liệu gốc hoặc ngôn ngữ giao diện.',
    options: [
      { value: 'vi', label: 'Tiếng Việt' },
      { value: 'en', label: 'Tiếng Anh' },
    ],
  },
};

export function MemoryDialog({ onClose }: { onClose: () => void }) {
  const { user } = useAuth();
  const client = useQueryClient();
  const q = useQuery({
    queryKey: ['memories', user!.id],
    queryFn: ({ signal }) => api.memories(signal),
    retry: false,
  });
  const [editing, setEditing] = useState<Memory | null>(null);
  const [value, setValue] = useState('');
  const [confirm, setConfirm] = useState<Memory | 'all' | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const refresh = () => client.invalidateQueries({ queryKey: ['memories', user!.id] });
  async function remove() {
    setBusy(true);
    setError(null);
    try {
      // No bulk-delete endpoint exists. Only delete this user's loaded items.
      const targets = confirm === 'all' ? q.data || [] : confirm ? [confirm] : [];
      for (const item of targets) await api.deleteMemory(item.id);
      setConfirm(null);
      setEditing(null);
    } catch (e) {
      setError(e);
    } finally {
      await refresh();
      setBusy(false);
    }
  }
  return (
    <Modal
      title="Bộ nhớ cá nhân"
      onClose={() => {
        if (!busy) onClose();
      }}
    >
      <Notice>
        Chỉ lưu sở thích trình bày và phân tích. Không lưu thông tin cá nhân hoặc kết quả truy vấn.
      </Notice>
      {q.isPending ? (
        <Loading />
      ) : q.error ? (
        <ErrorState
          error={q.error}
          retry={() => {
            void q.refetch();
          }}
        />
      ) : !q.data?.length ? (
        <Empty
          title="Chưa có sở thích được lưu"
          description="Các sở thích được backend ghi nhận sẽ xuất hiện tại đây."
        />
      ) : (
        <div className="memory-list">
          {q.data.map((item) => (
            <div key={item.id} className="memory-item">
              {editing?.id === item.id ? (
                <form
                  className="space-y-3"
                  onSubmit={async (e) => {
                    e.preventDefault();
                    setBusy(true);
                    setError(null);
                    try {
                      await api.updateMemory(item.id, value.trim(), item.version);
                      setEditing(null);
                      await refresh();
                    } catch (err) {
                      setError(err);
                    } finally {
                      setBusy(false);
                    }
                  }}
                >
                  {fields[item.key] ? (
                    <label className="space-y-2 block">
                      <span>{fields[item.key].title}</span>
                      <select
                        aria-label="Nội dung sở thích"
                        required
                        value={value}
                        onChange={(e) => setValue(e.target.value)}
                        disabled={busy}
                      >
                        {!fields[item.key].options.some((option) => option.value === value) && (
                          <option value={value} disabled>
                            Chọn giá trị mới
                          </option>
                        )}
                        {fields[item.key].options.map((option) => (
                          <option key={option.value} value={option.value}>
                            {option.label}
                          </option>
                        ))}
                      </select>
                    </label>
                  ) : (
                    <textarea
                      aria-label="Nội dung sở thích"
                      required
                      maxLength={item.key.startsWith('presentation.') ? 300 : 2000}
                      value={value}
                      onChange={(e) => setValue(e.target.value)}
                    />
                  )}
                  <div className="flex justify-end gap-2">
                    <Button
                      type="button"
                      variant="ghost"
                      disabled={busy}
                      onClick={() => setEditing(null)}
                    >
                      Hủy
                    </Button>
                    <Button
                      busy={busy}
                      disabled={
                        !value.trim() ||
                        (!!fields[item.key] &&
                          !fields[item.key].options.some((option) => option.value === value))
                      }
                    >
                      Lưu
                    </Button>
                  </div>
                </form>
              ) : (
                <>
                  <div className="flex justify-between gap-3">
                    <div className="space-y-1">
                      <p className="font-medium">
                        {fields[item.key]?.title ||
                          (item.key.startsWith('presentation.')
                            ? 'Sở thích cách trả lời'
                            : 'Sở thích cá nhân')}
                      </p>
                      <p>
                        {fields[item.key]?.options.find(
                          (option) => option.value === item.value_safe,
                        )?.label || item.value_safe}
                      </p>
                      {fields[item.key] && <small>{fields[item.key].description}</small>}
                      {item.key.startsWith('presentation.') && (
                        <small>
                          Ghi nhớ về cách trình bày câu trả lời. Bạn có thể sửa nội dung hoặc xóa
                          khi không còn muốn áp dụng.
                        </small>
                      )}
                    </div>
                    <div className="flex shrink-0">
                      <button
                        aria-label="Sửa sở thích"
                        className="icon-button"
                        onClick={() => {
                          setEditing(item);
                          setValue(item.value_safe);
                        }}
                      >
                        <Pencil size={17} />
                      </button>
                      <button
                        aria-label="Xóa sở thích"
                        className="icon-button text-error"
                        onClick={() => setConfirm(item)}
                      >
                        <Trash2 size={17} />
                      </button>
                    </div>
                  </div>
                  <small>
                    Cập nhật: {formatDate(item.updated_at)} · Hết hạn:{' '}
                    {item.expires_at ? formatDate(item.expires_at) : 'Theo chính sách lưu giữ'}
                  </small>
                </>
              )}
            </div>
          ))}
        </div>
      )}
      {error != null && <ErrorState error={error} />}
      {confirm && (
        <div className="space-y-3 mt-4">
          <Notice tone="warning">
            {confirm === 'all'
              ? 'Xóa toàn bộ sở thích của tài khoản hiện tại? Thao tác gửi DELETE cho từng mục.'
              : 'Bạn muốn xóa sở thích này?'}
          </Notice>
          <div className="flex justify-end gap-2">
            <Button variant="ghost" disabled={busy} onClick={() => setConfirm(null)}>
              Hủy
            </Button>
            <Button
              variant="danger"
              busy={busy}
              onClick={() => {
                void remove();
              }}
            >
              Xác nhận xóa
            </Button>
          </div>
        </div>
      )}
      <div className="dialog-footer">
        <Button
          variant="ghost"
          className="text-error"
          disabled={!q.data?.length || busy}
          onClick={() => setConfirm('all')}
        >
          <Trash2 size={16} />
          Xóa toàn bộ
        </Button>
        <Button variant="secondary" disabled={busy} onClick={onClose}>
          Đóng
        </Button>
      </div>
    </Modal>
  );
}
