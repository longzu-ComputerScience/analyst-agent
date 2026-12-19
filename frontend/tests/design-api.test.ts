import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { createHash, webcrypto } from 'node:crypto';
import { api } from '../src/api/endpoints';
import { setIdentity } from '../src/api/client';
import { followRun } from '../src/api/run-events';
import { reportHtml } from '../src/api/reports';

// This suite checks HTTP contracts; HTML sanitization remains in reports.ts.
vi.mock('dompurify', () => ({
  default: { sanitize: (html: string) => html.replace(/<style>[\s\S]*?<\/style>/g, '') },
}));

beforeEach(() => setIdentity('demo-south'));
afterEach(() => {
  setIdentity(null);
  vi.unstubAllGlobals();
});

describe('system design API paths', () => {
  const jsonEndpoints: [string, string, () => Promise<unknown>][] = [
    ['GET', '/demo-users', () => api.users()],
    ['POST', '/sessions', () => api.createSession('Test')],
    ['GET', '/sessions?limit=20', () => api.sessions()],
    ['GET', '/sessions/s1', () => api.session('s1')],
    [
      'POST',
      '/sessions/s1/runs',
      () => api.createRun('s1', { question: 'Test', mode: 'chat' }, 'run-key'),
    ],
    ['GET', '/runs/r1', () => api.run('r1')],
    ['POST', '/runs/r1/inputs', () => api.input('r1', { interaction_id: 'i1', answer: 'Test' })],
    ['POST', '/runs/r1/cancel', () => api.cancel('r1')],
    ['GET', '/approvals', () => api.approvals()],
    [
      'POST',
      '/approvals/a1/decision',
      () => api.decide('a1', { decision: 'approve' }, 'decision-key'),
    ],
    ['GET', '/results/q1', () => api.result('q1')],
    ['GET', '/memories', () => api.memories()],
    ['PATCH', '/memories/m1', () => api.updateMemory('m1', 'Test', 1)],
    ['DELETE', '/memories/m1', () => api.deleteMemory('m1')],
    ['GET', '/knowledge/documents', () => api.documents()],
    [
      'POST',
      '/knowledge/documents',
      () =>
        api.createDocument({ title: 'Test', doc_type: 'metric', content: 'Test', version: '1', citation_ref: 'METRIC_TEST', aliases: [], status: 'active' }),
    ],
    [
      'PATCH',
      '/knowledge/documents/d1',
      () => api.updateDocument('d1', { title: 'Test', doc_type: 'metric', content: 'Test', version: '2', citation_ref: 'METRIC_TEST', aliases: [], status: 'active' }),
    ],
    ['POST', '/knowledge/reindex', () => api.reindex()],
    ['GET', '/knowledge/jobs/j1', () => api.indexJob('j1')],
    ['GET', '/evals/runs', () => api.evals()],
    ['GET', '/evals/runs/e1', () => api.eval('e1')],
    ['GET', '/health/live', () => api.liveness()],
    ['GET', '/health/ready', () => api.health()],
  ];

  it.each(jsonEndpoints)('%s %s keeps the specified API path', async (method, endpoint, call) => {
    const fetchMock = vi
      .fn()
      .mockResolvedValue(new Response(JSON.stringify({ items: [], status: 'ok' })));
    vi.stubGlobal('fetch', fetchMock);
    await call();
    const [url, options] = fetchMock.mock.calls[0];
    expect(url).toBe(`/api/v1${endpoint}`);
    expect(options.method).toBe(method);
    expect(options.headers.get('X-Demo-User-Id')).toBe('demo-south');
  });

  it('streams progress with the identity and reconnect cursor headers', async () => {
    const fetchMock = vi.fn().mockResolvedValue(
      new Response(
        'id: 2\nevent: run.status\ndata: {"run_id":"r/1","payload_safe":{"status":"running"}}\n\n',
        {
          headers: { 'Content-Type': 'text/event-stream' },
        },
      ),
    );
    vi.stubGlobal('fetch', fetchMock);
    const controller = new AbortController();
    const onEvent = vi.fn(() => controller.abort());
    await followRun('r/1', {
      signal: controller.signal,
      cursor: '1',
      onEvent,
      onConnection: vi.fn(),
      onSnapshot: vi.fn(),
    });
    const [url, options] = fetchMock.mock.calls[0];
    expect(url).toBe('/api/v1/runs/r%2F1/events');
    expect(options.headers.get('Accept')).toBe('text/event-stream');
    expect(options.headers.get('X-Demo-User-Id')).toBe('demo-south');
    expect(options.headers.get('Last-Event-ID')).toBe('1');
    expect(onEvent).toHaveBeenCalledWith(expect.objectContaining({ event_id: '2', run_id: 'r/1' }));
  });

  it('downloads a report through the specified endpoint and identity header', async () => {
    const fetchMock = vi
      .fn()
      .mockResolvedValue(
        new Response('<p>Report</p>', { headers: { 'Content-Type': 'text/html' } }),
      );
    vi.stubGlobal('fetch', fetchMock);
    await expect(reportHtml('report/1')).resolves.toBe('<p>Report</p>');
    const [url, options] = fetchMock.mock.calls[0];
    expect(url).toBe('/api/v1/reports/report%2F1/html');
    expect(options.headers.get('Accept')).toBe('text/html');
    expect(options.headers.get('X-Demo-User-Id')).toBe('demo-south');
  });

  it('reattaches only the report stylesheet that matches the server policy', async () => {
    const css = 'body { color: navy; }';
    const hash = createHash('sha256').update(css).digest('base64');
    const response = (style: string) => new Response(
      `<html><head><style>${style}</style><style>p { display: none; }</style></head><body>Report</body></html>`,
      { headers: { 'Content-Security-Policy': `default-src 'none'; style-src 'sha256-${hash}'; sandbox` } },
    );
    vi.stubGlobal('crypto', webcrypto);
    vi.stubGlobal('fetch', vi.fn()
      .mockResolvedValueOnce(response(css))
      .mockResolvedValueOnce(response('body { color: red; }')));

    const styled = await reportHtml('r1');
    expect(styled).toContain(`<style>${css}</style>`);
    expect(styled).not.toContain('display: none');
    await expect(reportHtml('r1')).resolves.not.toContain('<style>');
  });
});
