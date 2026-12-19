import { useEffect, useState } from 'react';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { api } from '../api/endpoints';
import { useAuth } from './auth';
import { followRun } from '../api/run-events';
import type { Run, RunEvent } from '../api/contracts';
export const terminal = (run?: Run) =>
  !!run && ['succeeded', 'failed', 'cancelled'].includes(run.status);
export const statusLabel: Record<Run['status'], string> = {
  queued: 'Đang chờ xử lý',
  running: 'Đang phân tích',
  waiting_approval: 'Chờ phê duyệt',
  waiting_input: 'Cần bạn phản hồi',
  succeeded: 'Hoàn tất',
  failed: 'Xử lý không thành công',
  cancelled: 'Đã dừng',
};
export function useRun(id?: string | null) {
  const { user } = useAuth();
  const client = useQueryClient();
  const [events, setEvents] = useState<RunEvent[]>([]);
  const [connection, setConnection] = useState<string | null>(null);
  const query = useQuery({
    queryKey: ['run', user?.id, id],
    queryFn: ({ signal }) => api.run(id!, signal),
    enabled: !!id && !!user,
    retry: false,
    refetchInterval: (q) => (q.state.error || terminal(q.state.data) ? false : 2500),
  });
  const active = !!id && !!query.data && !terminal(query.data);
  useEffect(() => {
    setEvents([]);
    setConnection(null);
  }, [id, user?.id]);
  useEffect(() => {
    if (!active || !id) return;
    const controller = new AbortController();
    void followRun(id, {
      signal: controller.signal,
      onEvent: (event) => {
        setEvents((list) =>
          list.some((e) => e.event_id && e.event_id === event.event_id)
            ? list
            : [...list.slice(-49), event],
        );
        void client.invalidateQueries({ queryKey: ['run', user?.id, id] });
        if (['result.ready', 'run.failed', 'input.required', 'approval.required'].includes(event.type))
          void client.invalidateQueries({ queryKey: ['session', user?.id] });
        if (event.type === 'session.title_updated') {
          void client.invalidateQueries({ queryKey: ['session', user?.id] });
          void client.invalidateQueries({ queryKey: ['sessions', user?.id] });
        }
      },
      onConnection: setConnection,
      onSnapshot: () => {
        void client.invalidateQueries({ queryKey: ['run', user?.id, id] });
        void client.invalidateQueries({ queryKey: ['session', user?.id] });
      },
    });
    return () => controller.abort();
  }, [active, id, user?.id, client]);
  return { ...query, events, connection };
}
