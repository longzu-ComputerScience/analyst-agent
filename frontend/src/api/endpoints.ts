import { collection, request } from './client';
import type {
  Approval,
  BusinessReport,
  CreateRun,
  Decision,
  DemoUser,
  EvalRun,
  ObservationOverview,
  ObservationDetail,
  IndexJob,
  KnowledgeDocument,
  KnowledgeHistory,
  KnowledgeEvent,
  LoginRequest,
  LoginResponse,
  Memory,
  Page,
  QueryResult,
  Run,
  Session,
  SessionDetail,
  UpdateSession,
} from './contracts';
const segment = (id: string) => encodeURIComponent(id);
const list = async <T>(path: string, signal?: AbortSignal) =>
  collection(await request<T[] | Page<T>>(path, { signal }));

export const api = {
  // Proposed password-login extension. See docs/LOGIN_API.md.
  login: (body: LoginRequest) => request<LoginResponse>('/auth/login', { method: 'POST', body }),
  users: (signal?: AbortSignal) => list<DemoUser>('/demo-users', signal),
  sessions: (cursor?: string, signal?: AbortSignal) =>
    request<Page<Session> | Session[]>(
      `/sessions?limit=20${cursor ? `&cursor=${segment(cursor)}` : ''}`,
      { signal },
    ),
  session: (id: string, signal?: AbortSignal) =>
    request<SessionDetail>(`/sessions/${segment(id)}`, { signal }),
  createSession: (title?: string) =>
    request<Session>('/sessions', { method: 'POST', body: { title } }),
  // Proposed session-management extension. See docs/SESSION_API.md.
  updateSession: (id: string, body: UpdateSession) =>
    request<Session>(`/sessions/${segment(id)}`, { method: 'PATCH', body }),
  deleteSession: (id: string) => request<void>(`/sessions/${segment(id)}`, { method: 'DELETE' }),
  createRun: (sessionId: string, input: CreateRun, key: string) =>
    request<Run>(`/sessions/${segment(sessionId)}/runs`, { method: 'POST', body: input, key }),
  run: (id: string, signal?: AbortSignal) => request<Run>(`/runs/${segment(id)}`, { signal }),
  input: (
    id: string,
    body: {
      interaction_id: string;
      answer?: string;
      plan_patch?: { dimensions: string[] };
      memory_action?: 'replace' | 'keep';
    },
  ) => request<Run>(`/runs/${segment(id)}/inputs`, { method: 'POST', body }),
  cancel: (id: string) => request<void>(`/runs/${segment(id)}/cancel`, { method: 'POST' }),
  result: (id: string, signal?: AbortSignal) =>
    request<QueryResult>(`/results/${segment(id)}`, { signal }),
  approvals: (signal?: AbortSignal) => list<Approval>('/approvals', signal),
  decide: (id: string, body: Decision, key: string) =>
    request<{ approval_id: string; run_id: string; status: 'queued' }>(
      `/approvals/${segment(id)}/decision`,
      { method: 'POST', body, key },
    ),
  memories: (signal?: AbortSignal) => list<Memory>('/memories', signal),
  updateMemory: (id: string, value_safe: string, version: number) =>
    request<Memory>(`/memories/${segment(id)}`, { method: 'PATCH', body: { value_safe, version } }),
  deleteMemory: (id: string) => request<void>(`/memories/${segment(id)}`, { method: 'DELETE' }),
  documents: (signal?: AbortSignal) => list<KnowledgeDocument>('/knowledge/documents', signal),
  createDocument: (body: Pick<KnowledgeDocument, 'title' | 'doc_type' | 'content' | 'citation_ref' | 'aliases' | 'status' | 'version'>) =>
    request<KnowledgeDocument & { index_job_id?: string }>('/knowledge/documents', {
      method: 'POST',
      body,
    }),
  updateDocument: (id: string, body: Pick<KnowledgeDocument, 'title' | 'doc_type' | 'content' | 'citation_ref' | 'aliases' | 'status' | 'version'> & { base_document_id?: string }) =>
    request<KnowledgeDocument & { index_job_id?: string }>(`/knowledge/documents/${segment(id)}`, {
      method: 'PATCH',
      body,
    }),
  knowledgeHistory: (id: string, signal?: AbortSignal) =>
    request<KnowledgeHistory>(`/knowledge/documents/${segment(id)}/history`, { signal }),
  activateKnowledgeVersion: (id: string, body: { latest_version: number; active_version: number | null; reason: string }) =>
    request<IndexJob>(`/knowledge/documents/${segment(id)}/activate`, { method: 'POST', body }),
  knowledgeEvents: (signal?: AbortSignal) => list<KnowledgeEvent>('/knowledge/events', signal),
  retryKnowledgeIndex: (id: string) =>
    request<IndexJob>(`/knowledge/documents/${segment(id)}/retry`, { method: 'POST', body: {} }),
  reindex: () => request<IndexJob>('/knowledge/reindex', { method: 'POST', body: {} }),
  indexJob: (id: string, signal?: AbortSignal) =>
    request<IndexJob>(`/knowledge/jobs/${segment(id)}`, { signal }),
  observability: (hours: number, signal?: AbortSignal) => request<ObservationOverview>(`/observability/overview?hours=${hours}`, { signal }),
  observationRun: (id: string, signal?: AbortSignal) => request<ObservationDetail>(`/observability/runs/${segment(id)}`, { signal }),
  evals: (signal?: AbortSignal) => list<EvalRun>('/evals/runs', signal),
  eval: (id: string, signal?: AbortSignal) =>
    request<EvalRun>(`/evals/runs/${segment(id)}`, { signal }),
  health: (signal?: AbortSignal) => request<{ status: string }>('/health/ready', { signal }),
  liveness: (signal?: AbortSignal) => request<{ status: string }>('/health/live', { signal }),
};
export type { BusinessReport };
