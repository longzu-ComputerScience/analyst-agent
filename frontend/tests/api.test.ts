import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { ApiError, request, setIdentity } from '../src/api/client';
import { api } from '../src/api/endpoints';
import { SseDecoder } from '../src/api/run-events';

afterEach(() => {
  setIdentity(null);
  vi.unstubAllGlobals();
});
describe('API transport and contract routes', () => {
  beforeEach(() => {
    setIdentity('demo-south');
  });
  it('posts login credentials to the proposed endpoint without role or scope', async () => {
    setIdentity(null);
    const mock = vi.fn().mockResolvedValue(
      new Response(
        JSON.stringify({
          request_id: 'req-login',
          user: { id: 'demo-marketing', username: 'trang.nguyen@vietket.vn' },
        }),
      ),
    );
    vi.stubGlobal('fetch', mock);
    await api.login({ username: 'trang.nguyen@vietket.vn', password: 'example-password' });
    const [path, options] = mock.mock.calls[0];
    expect(path).toBe('/api/v1/auth/login');
    expect(options.method).toBe('POST');
    expect(options.headers.get('X-Demo-User-Id')).toBeNull();
    expect(JSON.parse(options.body)).toEqual({
      username: 'trang.nguyen@vietket.vn',
      password: 'example-password',
    });
    expect(options.signal).toBeInstanceOf(AbortSignal);
  });
  it('creates runs with the documented path and idempotency header, without sending client role/scope', async () => {
    const fetchMock = vi
      .fn()
      .mockResolvedValue(
        new Response(JSON.stringify({ run_id: 'run-1', status: 'queued' }), { status: 202 }),
      );
    vi.stubGlobal('fetch', fetchMock);
    await api.createRun(
      'session/one',
      { question: 'GMV tháng 9?', mode: 'chat' },
      'stable-retry-key',
    );
    const [path, options] = fetchMock.mock.calls[0];
    expect(path).toBe('/api/v1/sessions/session%2Fone/runs');
    expect(options.method).toBe('POST');
    expect(options.headers.get('X-Demo-User-Id')).toBe('demo-south');
    expect(options.headers.get('Idempotency-Key')).toBe('stable-retry-key');
    expect(JSON.parse(options.body)).toEqual({ question: 'GMV tháng 9?', mode: 'chat' });
  });
  it('preserves structured errors including EVENT_CURSOR_EXPIRED and request ID', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn().mockResolvedValue(
        new Response(
          JSON.stringify({
            request_id: 'req-1',
            error: {
              code: 'EVENT_CURSOR_EXPIRED',
              message: 'Con trỏ đã hết hạn',
              retryable: false,
            },
          }),
          { status: 409 },
        ),
      ),
    );
    await expect(request('/runs/one')).rejects.toMatchObject({
      status: 409,
      code: 'EVENT_CURSOR_EXPIRED',
      requestId: 'req-1',
    });
  });
  it('handles 204 deletion without parsing JSON', async () => {
    const mock = vi.fn().mockResolvedValue(new Response(null, { status: 204 }));
    vi.stubGlobal('fetch', mock);
    await expect(api.deleteMemory('memory-1')).resolves.toBeUndefined();
    expect(mock.mock.calls[0][0]).toBe('/api/v1/memories/memory-1');
  });
  it('uses the proposed session-management endpoints with encoded IDs and minimal bodies', async () => {
    const mock = vi
      .fn()
      .mockResolvedValueOnce(
        new Response(JSON.stringify({ session_id: 'session/one', title: 'Tên mới', pinned: true })),
      )
      .mockResolvedValueOnce(new Response(null, { status: 204 }));
    vi.stubGlobal('fetch', mock);
    await api.updateSession('session/one', { title: 'Tên mới', pinned: true });
    await expect(api.deleteSession('session/one')).resolves.toBeUndefined();
    expect(mock.mock.calls[0][0]).toBe('/api/v1/sessions/session%2Fone');
    expect(mock.mock.calls[0][1].method).toBe('PATCH');
    expect(JSON.parse(mock.mock.calls[0][1].body)).toEqual({ title: 'Tên mới', pinned: true });
    expect(mock.mock.calls[0][1].headers.get('X-Demo-User-Id')).toBe('demo-south');
    expect(mock.mock.calls[1][0]).toBe('/api/v1/sessions/session%2Fone');
    expect(mock.mock.calls[1][1].method).toBe('DELETE');
    expect(mock.mock.calls[1][1].body).toBeUndefined();
  });
  it('aborts requests from the previous identity and discards late results', async () => {
    let release!: (value: Response) => void;
    let capturedSignal: AbortSignal | undefined;
    vi.stubGlobal(
      'fetch',
      vi.fn((_url, options) => {
        capturedSignal = options.signal;
        return new Promise<Response>((resolve) => {
          release = resolve;
        });
      }),
    );
    const pending = request('/sessions');
    setIdentity('demo-admin');
    expect(capturedSignal?.aborted).toBe(true);
    release(new Response(JSON.stringify({ items: ['previous-user-secret'] })));
    await expect(pending).rejects.toMatchObject({ name: 'AbortError' });
  });
  it('does not substitute mock results on a backend network error', async () => {
    vi.stubGlobal('fetch', vi.fn().mockRejectedValue(new TypeError('fetch failed')));
    await expect(api.users()).rejects.toBeInstanceOf(ApiError);
    await expect(api.users()).rejects.toMatchObject({ code: 'NETWORK_ERROR' });
  });
  it('sends plan input and approval decisions to documented endpoints', async () => {
    const mock = vi.fn().mockImplementation(() => Promise.resolve(new Response('{}')));
    vi.stubGlobal('fetch', mock);
    await api.input('run-1', {
      interaction_id: 'input-1',
      plan_patch: { dimensions: ['category'] },
    });
    await api.decide(
      'approval-1',
      { decision: 'use_alternative', alternative_id: 'cheap-1' },
      'key-1',
    );
    expect(mock.mock.calls.map((c) => c[0])).toEqual([
      '/api/v1/runs/run-1/inputs',
      '/api/v1/approvals/approval-1/decision',
    ]);
  });
});
describe('SSE frames', () => {
  it('handles CRLF and a JSON frame split across arbitrary network chunks', () => {
    const decoder = new SseDecoder();
    expect(decoder.push(': heartbeat\r\n\r\nid: 42\r\nevent: run.status\r\ndata: {"run_')).toEqual(
      [],
    );
    expect(decoder.push('id":"r1","payload_safe":{"status":"running"}}\r')).toEqual([]);
    expect(decoder.push('\n\r\n')).toEqual([
      {
        id: '42',
        event: 'run.status',
        data: '{"run_id":"r1","payload_safe":{"status":"running"}}',
      },
    ]);
  });
  it('handles multiple events and multiline data while ignoring comments', () => {
    const decoder = new SseDecoder();
    const events = decoder.push(
      'id: 1\nevent: input.required\ndata: first\ndata: second\n\nid: 2\ndata: done\n\n',
    );
    expect(events).toEqual([
      { id: '1', event: 'input.required', data: 'first\nsecond' },
      { id: '2', event: 'message', data: 'done' },
    ]);
  });
  it('rejects unbounded incomplete event data', () => {
    expect(() => new SseDecoder().push('x'.repeat(1_048_577))).toThrow();
  });
});
