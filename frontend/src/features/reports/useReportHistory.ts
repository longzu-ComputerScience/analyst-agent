import { useEffect } from 'react';
import { useInfiniteQuery, useQueries, useQueryClient } from '@tanstack/react-query';
import { api } from '../../api/endpoints';
import type { DemoUser, Run } from '../../api/contracts';
import { terminal } from '../../app/useRun';
import { collectReports } from './reportModel';

export function useReportHistory(user: DemoUser, selected?: Run) {
  const client = useQueryClient();
  const sessions = useInfiniteQuery({
    queryKey: ['sessions', user.id],
    queryFn: ({ pageParam, signal }) => api.sessions(pageParam, signal),
    initialPageParam: undefined as string | undefined,
    getNextPageParam: (page) => (Array.isArray(page) ? undefined : page.next_cursor || undefined),
    retry: false,
  });
  const list =
    sessions.data?.pages.flatMap((page) => (Array.isArray(page) ? page : page.items)) || [];
  const details = useQueries({
    queries: list.map((session) => ({
      queryKey: ['session', user.id, session.session_id],
      queryFn: ({ signal }: { signal: AbortSignal }) => api.session(session.session_id, signal),
      retry: false,
    })),
  });
  const refs = [
    ...new Set(
      details.flatMap((query) => {
        const runs = query.data?.runs;
        return runs?.length
          ? runs
              .filter((run) => run.mode === 'business_report' && !terminal(run))
              .map((run) => run.run_id)
          : query.data?.messages?.flatMap((message) => (message.run_id ? [message.run_id] : [])) ||
              [];
      }),
    ),
  ];
  const snapshots = useQueries({
    queries: refs.map((id) => ({
      queryKey: ['run', user.id, id],
      queryFn: ({ signal }: { signal: AbortSignal }) => api.run(id, signal),
      retry: false,
      refetchInterval: (query: { state: { data?: Run; error: unknown } }) =>
        !query.state.error &&
        query.state.data?.mode === 'business_report' &&
        !terminal(query.state.data)
          ? 2500
          : false,
    })),
  });
  const finished = snapshots.flatMap((query) =>
    query.data?.mode === 'business_report' && terminal(query.data) ? [query.data] : [],
  );
  const finishedKey = finished
    .map((run) => `${run.run_id}:${run.status}`)
    .sort()
    .join(',');
  useEffect(() => {
    for (const run of finished)
      void client.invalidateQueries({ queryKey: ['session', user.id, run.session_id] });
  }, [finishedKey, client, user.id]);

  const entries = collectReports(
    [
      ...details.flatMap((query) => query.data?.runs || []),
      ...snapshots.flatMap((query) => (query.data ? [query.data] : [])),
      ...(selected ? [selected] : []),
    ],
    user,
  );
  const partial =
    details.some((query) => query.isError) || snapshots.some((query) => query.isError);
  const fetching =
    sessions.isFetching ||
    details.some((query) => query.isFetching) ||
    snapshots.some((query) => query.isFetching);
  const loading =
    sessions.isPending ||
    (!entries.length &&
      (details.some((query) => query.isPending) || snapshots.some((query) => query.isPending)));
  const updatedAt = Math.max(
    sessions.dataUpdatedAt,
    ...details.map((query) => query.dataUpdatedAt),
    ...snapshots.map((query) => query.dataUpdatedAt),
  );
  async function refresh() {
    await Promise.allSettled([
      sessions.refetch(),
      ...details.map((query) => query.refetch()),
      ...snapshots.map((query) => query.refetch()),
    ]);
  }
  return { entries, sessions, partial, fetching, loading, updatedAt, refresh };
}
