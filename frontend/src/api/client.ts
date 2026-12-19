import type { ApiErrorBody } from './contracts';

export const API_BASE = (import.meta.env.VITE_API_BASE_URL || '/api/v1').replace(/\/$/, '');
export const IS_DEMO = import.meta.env.MODE === 'demo';
let identity: string | null = null;
let identityVersion = 0;
const activeRequests = new Set<AbortController>();
export function setIdentity(value: string | null) {
  if (identity !== value) {
    identityVersion++;
    activeRequests.forEach((c) => c.abort());
    activeRequests.clear();
    identity = value;
  }
}
export const getIdentity = () => identity;
export const getIdentityVersion = () => identityVersion;
export class ApiError extends Error {
  constructor(
    public status: number,
    public code: string,
    message: string,
    public retryable = false,
    public requestId?: string,
  ) {
    super(message);
    this.name = 'ApiError';
  }
}
export function newKey() {
  return crypto.randomUUID();
}
export function headersForRequest(idempotencyKey?: string, json = true) {
  const headers = new Headers({ Accept: 'application/json' });
  if (json) headers.set('Content-Type', 'application/json');
  if (identity) headers.set('X-Demo-User-Id', identity);
  if (idempotencyKey) headers.set('Idempotency-Key', idempotencyKey);
  return headers;
}
export async function checkResponse(response: Response) {
  if (response.ok) return;
  const body = (await response.json().catch(() => null)) as ApiErrorBody | null;
  const safeMessage =
    body?.error?.message ||
    (response.status === 404
      ? 'Không tìm thấy tài nguyên hoặc bạn không có quyền xem.'
      : 'Không thể xử lý yêu cầu. Vui lòng thử lại.');
  throw new ApiError(
    response.status,
    body?.error?.code || 'HTTP_ERROR',
    safeMessage,
    body?.error?.retryable,
    body?.request_id,
  );
}
export async function request<T>(
  path: string,
  options: { method?: string; body?: unknown; signal?: AbortSignal; key?: string } = {},
): Promise<T> {
  const controller = new AbortController();
  const epoch = identityVersion;
  const abort = () => controller.abort();
  options.signal?.addEventListener('abort', abort, { once: true });
  if (options.signal?.aborted) controller.abort();
  activeRequests.add(controller);
  try {
    if (controller.signal.aborted) throw new DOMException('Aborted', 'AbortError');
    let response: Response;
    if (IS_DEMO) {
      const { mockRequest } = await import('../mocks/server');
      response = await mockRequest(
        path,
        options.method || 'GET',
        options.body,
        identity,
        options.key,
      );
    } else {
      response = await fetch(`${API_BASE}${path}`, {
        method: options.method || 'GET',
        headers: headersForRequest(options.key, options.body !== undefined),
        body: options.body === undefined ? undefined : JSON.stringify(options.body),
        signal: controller.signal,
      });
    }
    if (epoch !== identityVersion || controller.signal.aborted)
      throw new DOMException('Aborted', 'AbortError');
    await checkResponse(response);
    if (response.status === 204) return undefined as T;
    return (await response.json()) as T;
  } catch (error) {
    if (error instanceof TypeError)
      throw new ApiError(
        0,
        'NETWORK_ERROR',
        'Chưa kết nối được máy chủ. Kiểm tra backend và cấu hình địa chỉ API.',
        true,
      );
    throw error;
  } finally {
    activeRequests.delete(controller);
    options.signal?.removeEventListener('abort', abort);
  }
}
export function collection<T>(value: T[] | { items: T[] }): T[] {
  return Array.isArray(value) ? value : value.items;
}
export function errorMessage(error: unknown) {
  return error instanceof Error ? error.message : 'Đã xảy ra lỗi. Vui lòng thử lại.';
}
