import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { mockReportHtml, mockRequest, resetMockData } from '../src/mocks/server';
beforeEach(() => {
  const store = new Map<string, string>();
  vi.stubGlobal('localStorage', {
    getItem: (key: string) => store.get(key) || null,
    setItem: (key: string, value: string) => store.set(key, value),
  });
  vi.useFakeTimers();
});
afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
});
async function call(
  path: string,
  method = 'GET',
  body?: unknown,
  user: string | null = 'demo-marketing',
  key?: string,
) {
  const pending = mockRequest(path, method, body, user, key);
  await vi.advanceTimersByTimeAsync(125);
  return await pending;
}
describe('synthetic demo interactions (not production authorization tests)', () => {
  it('binds chat evidence to the matching result and account', async () => {
    const run = await (await call('/runs/demo-run-demo-marketing')).json();
    const { sql_answer, insight_report } = run.result;
    const path = `/results/${sql_answer.result_id}`;
    const saved = await (await call(path)).json();
    expect(saved.result_id).toBe(sql_answer.result_id);
    for (const insight of insight_report.insights) {
      for (const cell of insight.evidence)
        expect(saved.rows[cell.row_key][cell.column]).toBe(cell.value);
    }
    expect((await call(path, 'GET', undefined, 'demo-south')).status).toBe(404);
    expect((await call('/results/missing')).status).toBe(404);
  });
  it('normalizes old cached approval acknowledgments without changing the recorded decision', async () => {
    const body = { decision: 'reject' };
    await call('/approvals/demo-approval/decision', 'POST', body, 'demo-admin', 'old-decision');
    const store = JSON.parse(localStorage.getItem('vietket.synthetic-ui.v2')!);
    store.keys['demo-admin:/approvals/demo-approval/decision:old-decision'].response.status =
      'rejected';
    localStorage.setItem('vietket.synthetic-ui.v2', JSON.stringify(store));
    const response = await call(
      '/approvals/demo-approval/decision',
      'POST',
      body,
      'demo-admin',
      'old-decision',
    );
    expect(response.status).toBe(202);
    expect((await response.json()).status).toBe('queued');
    const history = (await (await call('/approvals', 'GET', undefined, 'demo-admin')).json())
      .items[0];
    expect(history.status).toBe('rejected');
    expect(history.decision.decision).toBe('reject');
    expect(
      (
        await call(
          '/approvals/demo-approval/decision',
          'POST',
          { decision: 'approve' },
          'demo-admin',
          'old-decision',
        )
      ).status,
    ).toBe(409);
  });
  it('upgrades a cached run creation response with a stable request_id without creating another run', async () => {
    const path = '/sessions/demo-session-demo-marketing/runs';
    const body = { question: 'GMV?', mode: 'chat' };
    const created = await (await call(path, 'POST', body, 'demo-marketing', 'old-run')).json();
    const store = JSON.parse(localStorage.getItem('vietket.synthetic-ui.v2')!);
    delete store.keys[`demo-marketing:${path}:old-run`].response.request_id;
    localStorage.setItem('vietket.synthetic-ui.v2', JSON.stringify(store));
    const replay = await (await call(path, 'POST', body, 'demo-marketing', 'old-run')).json();
    expect(replay.request_id).toMatch(/^req-.+/);
    expect(replay.run_id).toBe(created.run_id);
    expect(await (await call(path, 'POST', body, 'demo-marketing', 'old-run')).json()).toEqual(
      replay,
    );
    expect(
      Object.keys(JSON.parse(localStorage.getItem('vietket.synthetic-ui.v2')!).runs),
    ).toHaveLength(Object.keys(store.runs).length);
  });
  it('returns owner_id consistently without exposing the internal session owner field', async () => {
    const response = await call('/sessions', 'POST', { title: 'Contract test' });
    expect(response.status).toBe(201);
    const session = await response.json();
    expect(session).toMatchObject({
      session_id: expect.any(String),
      owner_id: 'demo-marketing',
      created_at: expect.any(String),
    });
    expect(session).not.toHaveProperty('owner');
    await call(`/sessions/${session.session_id}/runs`, 'POST', { question: 'GMV?', mode: 'chat' });
    const detail = await (await call(`/sessions/${session.session_id}`)).json();
    expect(detail.owner_id).toBe(session.owner_id);
    expect(detail).not.toHaveProperty('owner');
    const list = await (await call('/sessions')).json();
    expect(
      list.items.every(
        (item: Record<string, unknown>) => item.owner_id === 'demo-marketing' && !('owner' in item),
      ),
    ).toBe(true);
  });
  it('returns a request_id for new, seeded and previously saved runs with all required snapshot fields', async () => {
    const created = await (
      await call('/sessions/demo-session-demo-marketing/runs', 'POST', {
        question: 'GMV?',
        mode: 'chat',
      })
    ).json();
    expect(created.request_id).toMatch(/^req-.+/);
    // Existing localStorage fixtures have no request_id; they must still be readable.
    const store = JSON.parse(localStorage.getItem('vietket.synthetic-ui.v2')!);
    delete store.runs[created.run_id].request_id;
    localStorage.setItem('vietket.synthetic-ui.v2', JSON.stringify(store));
    for (const id of [created.run_id, 'demo-run-demo-marketing']) {
      const first = await (await call(`/runs/${id}`)).json();
      const second = await (await call(`/runs/${id}`)).json();
      expect(first).toMatchObject({
        request_id: expect.stringMatching(/^req-.+/),
        session_id: expect.any(String),
        run_id: id,
        status: expect.any(String),
      });
      for (const field of ['result', 'interaction', 'error']) expect(first).toHaveProperty(field);
      expect(second.request_id).not.toBe(first.request_id);
      expect(first).not.toHaveProperty('owner');
      expect(first).not.toHaveProperty('tick');
    }
    const session = await (await call('/sessions/demo-session-demo-marketing')).json();
    expect(session.runs.every((run: { request_id?: string }) => !!run.request_id)).toBe(true);
  });
  it.each(['approve', 'reject', 'use_alternative'] as const)(
    'records the %s decision and prevents a second decision',
    async (decision) => {
      const body = {
        decision,
        reason: '  Đã xem yêu cầu  ',
        ...(decision === 'use_alternative' ? { alternative_id: 'monthly' } : {}),
      };
      const response = await call(
        '/approvals/demo-approval/decision',
        'POST',
        body,
        'demo-admin',
        'review-key',
      );
      expect(response.status).toBe(202);
      const first = await response.json();
      expect(first).toMatchObject({
        approval_id: 'demo-approval',
        run_id: expect.any(String),
        status: 'queued',
      });
      const history = (await (await call('/approvals', 'GET', undefined, 'demo-admin')).json())
        .items[0];
      expect(history).toMatchObject({
        status: decision === 'reject' ? 'rejected' : 'approved',
        decision: { ...body, reason: 'Đã xem yêu cầu' },
      });
      expect(history.decided_by).toBeTruthy();
      expect(history.decided_at).toBeTruthy();
      const replay = await call(
        '/approvals/demo-approval/decision',
        'POST',
        body,
        'demo-admin',
        'review-key',
      );
      expect(replay.status).toBe(202);
      expect(await replay.json()).toEqual(first);
      expect(
        (
          await call(
            '/approvals/demo-approval/decision',
            'POST',
            { decision: 'reject' },
            'demo-admin',
            'different-key',
          )
        ).status,
      ).toBe(409);
    },
  );
  it.each(['approve', 'reject', 'use_alternative'] as const)(
    'acknowledges %s as queued while GET run keeps its real status',
    async (decision) => {
      const created = await (
        await call('/sessions/demo-session-demo-marketing/runs', 'POST', {
          question: 'GMV toàn bộ danh mục',
          mode: 'chat',
        })
      ).json();
      await vi.advanceTimersByTimeAsync(1500);
      const waiting = await (await call(`/runs/${created.run_id}`)).json();
      const id = waiting.interaction.payload.approval_id;
      const payload = {
        decision,
        ...(decision === 'use_alternative' ? { alternative_id: 'monthly' } : {}),
      };
      const response = await call(
        `/approvals/${id}/decision`,
        'POST',
        payload,
        'demo-admin',
        'actual-run-decision',
      );
      expect(response.status).toBe(202);
      const acknowledgment = await response.json();
      expect(acknowledgment).toMatchObject({
        approval_id: id,
        run_id: created.run_id,
        status: 'queued',
      });
      const snapshot = await (await call(`/runs/${created.run_id}`)).json();
      expect(snapshot.status).toBe(decision === 'reject' ? 'succeeded' : 'queued');
      if (decision === 'reject') expect(snapshot.result.sql_answer.status).toBe('cannot_answer');
      const replay = await call(
        `/approvals/${id}/decision`,
        'POST',
        payload,
        'demo-admin',
        'actual-run-decision',
      );
      expect(replay.status).toBe(202);
      expect(await replay.json()).toEqual(acknowledgment);
    },
  );
  it.each([
    { decision: 'unknown' },
    { decision: 'use_alternative' },
    { decision: 'use_alternative', alternative_id: 'invalid' },
    { decision: 'approve', alternative_id: 'monthly' },
    { decision: 'approve', reason: 42 },
    { decision: 'approve', reason: 'x'.repeat(2001) },
    { decision: 'approve', sql: 'SELECT 1' },
  ])('rejects invalid approval payload %# without consuming the request', async (body) => {
    expect(
      (await call('/approvals/demo-approval/decision', 'POST', body, 'demo-admin')).status,
    ).toBe(422);
    const queue = (await (await call('/approvals', 'GET', undefined, 'demo-admin')).json()).items;
    expect(queue[0].status).toBe('pending');
    expect(queue[0].decision).toBeUndefined();
  });
  it('does not let a decision revive a cancelled run', async () => {
    const run = await (
      await call('/sessions/demo-session-demo-marketing/runs', 'POST', {
        question: 'GMV toàn bộ danh mục',
        mode: 'chat',
      })
    ).json();
    await vi.advanceTimersByTimeAsync(1500);
    const waiting = await (await call(`/runs/${run.run_id}`)).json();
    const id = waiting.interaction.payload.approval_id;
    await call(`/runs/${run.run_id}/cancel`, 'POST');
    expect(
      (await call(`/approvals/${id}/decision`, 'POST', { decision: 'approve' }, 'demo-admin'))
        .status,
    ).toBe(409);
    expect((await (await call(`/runs/${run.run_id}`)).json()).status).toBe('cancelled');
  });
  it('accepts only a listed alternative and records it on the resumed demo run', async () => {
    const run = await (
      await call('/sessions/demo-session-demo-marketing/runs', 'POST', {
        question: 'GMV toàn bộ danh mục',
        mode: 'chat',
      })
    ).json();
    await vi.advanceTimersByTimeAsync(1500);
    const waiting = await (await call(`/runs/${run.run_id}`)).json();
    const id = waiting.interaction.payload.approval_id;
    expect(
      (await call(`/approvals/${id}/decision`, 'POST', { decision: 'approve' }, 'demo-marketing'))
        .status,
    ).toBe(403);
    expect(
      (
        await call(
          `/approvals/${id}/decision`,
          'POST',
          { decision: 'use_alternative', alternative_id: 'monthly' },
          'demo-admin',
        )
      ).status,
    ).toBe(202);
    const resumed = await (await call(`/runs/${run.run_id}`)).json();
    expect(resumed.options.approved_alternative_id).toBe('monthly');
    expect(resumed.status).toBe('queued');
  });
  it('preserves report period/scope and only exports the requested completed report for its owner', async () => {
    const session = await (await call('/sessions', 'POST', { title: 'Report' })).json();
    const options = {
      period: { start_date: '2026-09-01', end_date: '2026-09-30' },
      requested_scope: 'south',
    };
    const created = await (
      await call(
        `/sessions/${session.session_id}/runs`,
        'POST',
        {
          question: 'Tạo báo cáo kinh doanh tháng 9/2026',
          mode: 'business_report',
          options,
        },
        'demo-marketing',
        'report-key',
      )
    ).json();
    expect(created.options).toEqual(options);
    const id = `report-${created.run_id}`;
    await expect(mockReportHtml(id, null)).rejects.toMatchObject({ status: 401 });
    await expect(mockReportHtml(id, 'demo-south')).rejects.toMatchObject({ status: 404 });
    await expect(mockReportHtml('missing', 'demo-marketing')).rejects.toMatchObject({
      status: 404,
    });
    await expect(mockReportHtml(id, 'demo-marketing')).rejects.toMatchObject({ status: 409 });
    await vi.advanceTimersByTimeAsync(1500);
    const completed = await (await call(`/runs/${created.run_id}`)).json();
    expect(completed.result.business_report).toMatchObject({
      period: 'tháng 9/2026',
      period_kind: 'month',
      period_start: '2026-09-01',
      period_end: '2026-09-30',
      requested_scope: 'south',
      created_by: { id: 'demo-marketing' },
    });
    const html = await mockReportHtml(id, 'demo-marketing');
    expect(html).toContain('tháng 9/2026');
    expect(html).toContain('Miền Nam');
    expect(html).toContain(id);
    expect(html).not.toContain('quý 3/2026');
    // A second run must generate its own period, rather than reuse a static export.
    const next = await (
      await call(
        `/sessions/${session.session_id}/runs`,
        'POST',
        {
          question: 'Tạo báo cáo kinh doanh năm 2025',
          mode: 'business_report',
          options: {
            period: { start_date: '2025-01-01', end_date: '2025-12-31' },
            requested_scope: 'all',
          },
        },
        'demo-marketing',
        'year-key',
      )
    ).json();
    await vi.advanceTimersByTimeAsync(1500);
    await call(`/runs/${next.run_id}`);
    const yearHtml = await mockReportHtml(`report-${next.run_id}`, 'demo-marketing');
    expect(yearHtml).toContain('năm 2025');
    expect(yearHtml).toContain('Toàn quốc');
    expect(yearHtml).not.toContain('tháng 9/2026');
    expect(await mockReportHtml(id, 'demo-marketing')).toBe(html);
  });
  it('rejects report scopes outside the account and incomplete periods in demo', async () => {
    const session = await (
      await call('/sessions', 'POST', { title: 'Report' }, 'demo-south')
    ).json();
    const body = {
      question: 'Báo cáo',
      mode: 'business_report',
      options: {
        period: { start_date: '2026-07-01', end_date: '2026-09-30' },
        requested_scope: 'all',
      },
    };
    expect(
      (await call(`/sessions/${session.session_id}/runs`, 'POST', body, 'demo-south')).status,
    ).toBe(403);
    expect(
      (
        await call(
          `/sessions/${session.session_id}/runs`,
          'POST',
          {
            ...body,
            options: {
              ...body.options,
              requested_scope: 'south',
              period: { start_date: '2026-07-02', end_date: '2026-09-30' },
            },
          },
          'demo-south',
        )
      ).status,
    ).toBe(422);
    expect(
      (
        await call(
          `/sessions/${session.session_id}/runs`,
          'POST',
          {
            ...body,
            options: { ...body.options, requested_scope: 'south' },
          },
          'demo-south',
        )
      ).status,
    ).toBe(202);
  });
  it('escapes report text in the demo export', async () => {
    const session = await (await call('/sessions', 'POST', { title: 'Report' })).json();
    const run = await (
      await call(`/sessions/${session.session_id}/runs`, 'POST', {
        question: 'Báo cáo',
        mode: 'business_report',
        options: {
          period: { start_date: '2026-09-01', end_date: '2026-09-30' },
          requested_scope: 'all',
        },
      })
    ).json();
    await vi.advanceTimersByTimeAsync(1500);
    await call(`/runs/${run.run_id}`);
    const store = JSON.parse(localStorage.getItem('vietket.synthetic-ui.v2')!);
    store.runs[run.run_id].result.business_report.title = '<script>alert("x")</script>';
    localStorage.setItem('vietket.synthetic-ui.v2', JSON.stringify(store));
    const html = await mockReportHtml(`report-${run.run_id}`, 'demo-marketing');
    expect(html).toContain('&lt;script&gt;alert(&quot;x&quot;)&lt;/script&gt;');
    expect(html).not.toContain('<script>');
  });
  it('restores deleted memories for every account and returns approvals to pending', async () => {
    for (const id of ['demo-marketing', 'demo-south', 'demo-admin', 'demo-hr']) {
      expect((await call(`/memories/memory-${id}`, 'DELETE', undefined, id)).status).toBe(204);
    }
    await call(
      '/approvals/demo-approval/decision',
      'POST',
      { decision: 'approve' },
      'demo-admin',
      'decision-key',
    );
    expect((await (await call('/memories')).json()).items).toEqual([]);
    expect(
      (await (await call('/approvals', 'GET', undefined, 'demo-admin')).json()).items[0].status,
    ).toBe('approved');

    resetMockData();

    for (const id of ['demo-marketing', 'demo-south', 'demo-admin', 'demo-hr']) {
      const memories = (await (await call('/memories', 'GET', undefined, id)).json()).items;
      expect(memories).toHaveLength(1);
      expect(memories[0]).toMatchObject({ id: `memory-${id}`, version: 1 });
    }
    const approvals = (await (await call('/approvals', 'GET', undefined, 'demo-admin')).json())
      .items;
    expect(approvals).toHaveLength(1);
    expect(approvals[0]).toMatchObject({ approval_id: 'demo-approval', status: 'pending' });
    expect(approvals[0].decided_by).toBeUndefined();
    expect(approvals[0].decided_at).toBeUndefined();
    // The old idempotency key must not replay the previous approval after reset.
    expect(
      (
        await call(
          '/approvals/demo-approval/decision',
          'POST',
          { decision: 'reject' },
          'demo-admin',
          'decision-key',
        )
      ).status,
    ).toBe(202);
  });
  it('removes newly created sessions/runs, restores knowledge and clears index jobs', async () => {
    const session = await (await call('/sessions', 'POST', { title: 'Temporary' })).json();
    const run = await (
      await call(
        `/sessions/${session.session_id}/runs`,
        'POST',
        { question: 'GMV?', mode: 'chat' },
        'demo-marketing',
        'run-key',
      )
    ).json();
    const updated = await call(
      '/knowledge/documents/doc-gmv',
      'PATCH',
      { title: 'Changed', content: 'Changed', version: '1', citation_ref: 'METRIC_GMV' },
      'demo-admin',
    );
    expect(updated.status).toBe(200);
    expect(await updated.json()).toMatchObject({ version: 2, status: 'queued' });
    const job = await (await call('/knowledge/reindex', 'POST', {}, 'demo-admin')).json();

    resetMockData();

    const sessions = (await (await call('/sessions')).json()).items;
    expect(sessions).toHaveLength(1);
    expect(sessions[0].session_id).toBe('demo-session-demo-marketing');
    expect((await call(`/sessions/${session.session_id}`)).status).toBe(404);
    expect((await call(`/runs/${run.run_id}`)).status).toBe(404);
    expect(
      (await call(`/knowledge/jobs/${job.index_job_id}`, 'GET', undefined, 'demo-admin')).status,
    ).toBe(404);
    const documents = (
      await (await call('/knowledge/documents', 'GET', undefined, 'demo-admin')).json()
    ).items;
    expect(documents.find((doc: { id: string }) => doc.id === 'doc-gmv')).toMatchObject({
      title: 'Định nghĩa giá trị giao dịch GMV',
      version: '1',
    });
    expect(documents.find((doc: { id: string }) => doc.id === 'doc-orders')).toMatchObject({
      index_state: 'outdated',
      indexed_version: '1',
    });
  });
  it('leaves unrelated browser storage intact and is safe to repeat', async () => {
    localStorage.setItem('unrelated-app', 'keep-me');
    resetMockData();
    resetMockData();
    expect(localStorage.getItem('unrelated-app')).toBe('keep-me');
    expect((await (await call('/memories')).json()).items).toHaveLength(1);
    expect(
      (await (await call('/approvals', 'GET', undefined, 'demo-admin')).json()).items,
    ).toHaveLength(1);
  });
  it.each([
    ['trang.nguyen@vietket.vn', 'demo-marketing'],
    ['nam.le@vietket.vn', 'demo-south'],
    ['duc.vu@vietket.vn', 'demo-admin'],
    ['lan.tran@vietket.vn', 'demo-hr'],
  ])(
    'logs in as %s before an identity is selected, without persisting credentials',
    async (username, id) => {
      const save = vi.spyOn(localStorage, 'setItem');
      const response = await call(
        '/auth/login',
        'POST',
        { username, password: 'VietKet@2026' },
        null,
      );
      expect(response.status).toBe(200);
      const result = await response.json();
      expect(result.request_id).toEqual(expect.any(String));
      expect(result.user).toMatchObject({ id, username });
      expect(JSON.stringify(result)).not.toContain('VietKet@2026');
      expect(save).not.toHaveBeenCalled();
    },
  );
  it('normalizes the mock username without trimming passwords', async () => {
    const success = await call(
      '/auth/login',
      'POST',
      {
        username: '  TRANG.NGUYEN@VIETKET.VN  ',
        password: 'VietKet@2026',
      },
      null,
    );
    expect(success.status).toBe(200);
    const failure = await call(
      '/auth/login',
      'POST',
      {
        username: 'trang.nguyen@vietket.vn',
        password: ' VietKet@2026 ',
      },
      null,
    );
    expect(failure.status).toBe(401);
  });
  it('returns the same safe error for an unknown account and a wrong password', async () => {
    const wrong = await call(
      '/auth/login',
      'POST',
      {
        username: 'trang.nguyen@vietket.vn',
        password: 'wrong',
      },
      null,
    );
    const unknown = await call(
      '/auth/login',
      'POST',
      {
        username: 'unknown@vietket.vn',
        password: 'VietKet@2026',
      },
      null,
    );
    expect(wrong.status).toBe(401);
    expect(unknown.status).toBe(401);
    const wrongBody = await wrong.json();
    const unknownBody = await unknown.json();
    expect(wrongBody.error).toEqual(unknownBody.error);
    expect(wrongBody.error.code).toBe('INVALID_CREDENTIALS');
  });
  it.each([
    {},
    { username: '   ', password: 'VietKet@2026' },
    { username: 'trang.nguyen@vietket.vn', password: '' },
  ])('rejects missing login fields with 422: %j', async (body) => {
    const response = await call('/auth/login', 'POST', body, null);
    expect(response.status).toBe(422);
    expect((await response.json()).error.code).toBe('VALIDATION_ERROR');
  });
  it('isolates sessions between demo users', async () => {
    const response = await call('/sessions/demo-session-demo-south');
    expect(response.status).toBe(404);
  });
  it('persists renamed/pinned sessions, orders pins first and supports unpinning', async () => {
    const first = 'demo-session-demo-marketing';
    const created = await (await call('/sessions', 'POST', { title: 'Newer conversation' })).json();
    await call(
      `/sessions/${created.session_id}/runs`,
      'POST',
      { question: 'GMV?', mode: 'chat' },
      'demo-marketing',
      'pin-test',
    );
    const response = await call(`/sessions/${first}`, 'PATCH', {
      title: '  Phân tích quý 3  ',
      pinned: true,
    });
    expect(response.status).toBe(200);
    expect(await response.json()).toMatchObject({ title: 'Phân tích quý 3', pinned: true });
    const items = (await (await call('/sessions')).json()).items;
    expect(items[0]).toMatchObject({ session_id: first, title: 'Phân tích quý 3', pinned: true });
    expect((await (await call(`/sessions/${first}`)).json()).pinned).toBe(true);
    await call(`/sessions/${first}`, 'PATCH', { pinned: false });
    expect((await (await call(`/sessions/${first}`)).json()).pinned).toBe(false);
    resetMockData();
    const restored = await (await call(`/sessions/${first}`)).json();
    expect(restored.title).toBe('Biến động GMV theo danh mục Q3');
    expect(restored.pinned || false).toBe(false);
  });
  it.each([
    {},
    { title: '   ' },
    { title: 'a'.repeat(121) },
    { pinned: 'true' },
    { role: 'data_admin' },
  ])('rejects invalid session patches without changing the stored title: %j', async (body) => {
    expect((await call('/sessions/demo-session-demo-marketing', 'PATCH', body)).status).toBe(422);
    expect((await (await call('/sessions/demo-session-demo-marketing')).json()).title).toBe(
      'Biến động GMV theo danh mục Q3',
    );
  });
  it('does not allow renaming, pinning or deleting another owner’s session', async () => {
    expect(
      (await call('/sessions/demo-session-demo-south', 'PATCH', { title: 'Other user' })).status,
    ).toBe(404);
    expect(
      (await call('/sessions/demo-session-demo-south', 'PATCH', { pinned: true })).status,
    ).toBe(404);
    expect((await call('/sessions/demo-session-demo-south', 'DELETE')).status).toBe(404);
  });
  it('deletes an owned session with its runs and approvals while preserving memories', async () => {
    const response = await call(
      '/sessions/demo-session-demo-south',
      'DELETE',
      undefined,
      'demo-south',
    );
    expect(response.status).toBe(204);
    expect(
      (await call('/sessions/demo-session-demo-south', 'GET', undefined, 'demo-south')).status,
    ).toBe(404);
    expect((await call('/runs/demo-run-demo-south', 'GET', undefined, 'demo-south')).status).toBe(
      404,
    );
    expect((await (await call('/approvals', 'GET', undefined, 'demo-admin')).json()).items).toEqual(
      [],
    );
    expect(
      (await (await call('/memories', 'GET', undefined, 'demo-south')).json()).items,
    ).toHaveLength(1);
    resetMockData();
    expect(
      (await call('/sessions/demo-session-demo-south', 'GET', undefined, 'demo-south')).status,
    ).toBe(200);
  });
  it('rejects deletion while a run is active and permits deletion after it is stopped', async () => {
    const id = 'demo-session-demo-marketing';
    const run = await (
      await call(
        `/sessions/${id}/runs`,
        'POST',
        { question: 'GMV?', mode: 'chat' },
        'demo-marketing',
        'delete-active',
      )
    ).json();
    expect((await call(`/sessions/${id}`, 'DELETE')).status).toBe(409);
    await call(`/runs/${run.run_id}/cancel`, 'POST');
    expect((await call(`/sessions/${id}`, 'DELETE')).status).toBe(204);
    const store = JSON.parse(localStorage.getItem('vietket.synthetic-ui.v2')!);
    expect(Object.keys(store.keys)).toHaveLength(0);
    expect((await call(`/runs/${run.run_id}`)).status).toBe(404);
  });
  it('adds a conversation to history only after the first question is accepted', async () => {
    const created = await (
      await call('/sessions', 'POST', { title: 'GMV tháng 9/2026 là bao nhiêu?' })
    ).json();
    const beforeSend = (await (await call('/sessions')).json()).items;
    expect(
      beforeSend.some((s: { session_id: string }) => s.session_id === created.session_id),
    ).toBe(false);
    // The session is still available to the run endpoint, without a history entry.
    expect((await call(`/sessions/${created.session_id}`)).status).toBe(200);
    const accepted = await call(
      `/sessions/${created.session_id}/runs`,
      'POST',
      {
        question: 'GMV tháng 9/2026 là bao nhiêu?',
        mode: 'chat',
      },
      'demo-marketing',
      'first-question',
    );
    expect(accepted.status).toBe(202);
    const afterSend = (await (await call('/sessions')).json()).items;
    expect(
      afterSend.filter((s: { session_id: string }) => s.session_id === created.session_id),
    ).toHaveLength(1);
    expect(afterSend[0].title).toBe('GMV tháng 9/2026 là bao nhiêu?');
  });
  it('keeps a conversation out of history if its first question is rejected', async () => {
    const created = await (await call('/sessions', 'POST', { title: 'Hội thoại mới' })).json();
    expect(
      (
        await call(
          `/sessions/${created.session_id}/runs`,
          'POST',
          {
            question: '   ',
            mode: 'chat',
          },
          'demo-marketing',
          'invalid-question',
        )
      ).status,
    ).toBe(422);
    const items = (await (await call('/sessions')).json()).items;
    expect(items.some((s: { session_id: string }) => s.session_id === created.session_id)).toBe(
      false,
    );
  });
  it('does not show approval/eval data to a non-admin', async () => {
    expect((await call('/approvals')).status).toBe(403);
    expect((await call('/evals/runs')).status).toBe(403);
  });
  it('replays a submitted run for the same idempotency key and rejects changed payload', async () => {
    const body = { question: 'GMV?', mode: 'chat' };
    const path = '/sessions/demo-session-demo-marketing/runs';
    const a = await (await call(path, 'POST', body, 'demo-marketing', 'key')).json();
    const b = await (await call(path, 'POST', body, 'demo-marketing', 'key')).json();
    expect(a.run_id).toBe(b.run_id);
    expect(
      (await call(path, 'POST', { ...body, question: 'khác' }, 'demo-marketing', 'key')).status,
    ).toBe(409);
  });
  it('rejects conflicting memory versions', async () => {
    expect(
      (await call('/memories/memory-demo-marketing', 'PATCH', { value_safe: 'Mới', version: 0 }))
        .status,
    ).toBe(409);
  });
  it('creates a root-cause plan, resumes the same run and completes it', async () => {
    const created = await (
      await call(
        '/sessions/demo-session-demo-marketing/runs',
        'POST',
        { question: 'Phân tích biến động', mode: 'root_cause' },
        'demo-marketing',
        'root',
      )
    ).json();
    await vi.advanceTimersByTimeAsync(1500);
    const waiting = await (await call(`/runs/${created.run_id}`)).json();
    expect(waiting.status).toBe('waiting_input');
    await call(`/runs/${created.run_id}/inputs`, 'POST', {
      interaction_id: waiting.interaction.interaction_id,
      plan_patch: { dimensions: ['channel', 'seller', 'category'] },
    });
    await vi.advanceTimersByTimeAsync(1500);
    const progress = await (await call(`/runs/${created.run_id}`)).json();
    expect(progress.status).toBe('running');
    expect(progress.plan.map((step: { status: string }) => step.status)).toEqual([
      'completed',
      'running',
      'pending',
    ]);
    await vi.advanceTimersByTimeAsync(2000);
    const completed = await (await call(`/runs/${created.run_id}`)).json();
    expect(completed.run_id).toBe(created.run_id);
    expect(completed.status).toBe('succeeded');
    expect(
      completed.result.root_cause.steps.map((s: { dimension: string }) => s.dimension),
    ).toEqual(['channel', 'seller', 'category']);
    expect(completed.result.root_cause.contribution_rows[0].label).toBe('Sàn chính');
    expect(completed.result.root_cause.contribution_summary.total_change).toBe(17.8);
    const evidence = completed.result.root_cause.steps[0].result_ref;
    const saved = await (await call(`/results/${encodeURIComponent(evidence)}`)).json();
    expect(saved.rows[0]['Nhóm']).toBe('Sàn chính');
    expect(
      (await call(`/results/${encodeURIComponent(evidence)}`, 'GET', undefined, 'demo-admin'))
        .status,
    ).toBe(404);
  });

  it.each([
    { dimensions: [] },
    { dimensions: ['category', 'category'] },
    { dimensions: ['salary'] },
    { dimensions: ['category'], sql: 'DROP TABLE orders' },
  ])('keeps plan review open when the submitted patch is invalid: %j', async (patch) => {
    const created = await (
      await call(
        '/sessions/demo-session-demo-marketing/runs',
        'POST',
        { question: 'Phân tích biến động', mode: 'root_cause' },
        'demo-marketing',
        'plan',
      )
    ).json();
    await vi.advanceTimersByTimeAsync(1500);
    const waiting = await (await call(`/runs/${created.run_id}`)).json();
    expect(
      (
        await call(`/runs/${created.run_id}/inputs`, 'POST', {
          interaction_id: waiting.interaction.interaction_id,
          plan_patch: patch,
        })
      ).status,
    ).toBe(422);
    const unchanged = await (await call(`/runs/${created.run_id}`)).json();
    expect(unchanged.status).toBe('waiting_input');
    expect(unchanged.interaction.interaction_id).toBe(waiting.interaction.interaction_id);
  });
  it('keeps the regional demo breakdown and its SQL within the selected region', async () => {
    const session = await (
      await call('/sessions', 'POST', { title: 'Phân tích miền Nam' }, 'demo-south')
    ).json();
    const created = await (
      await call(
        `/sessions/${session.session_id}/runs`,
        'POST',
        { question: 'Phân tích GMV miền Nam', mode: 'root_cause' },
        'demo-south',
        'regional-root',
      )
    ).json();
    await vi.advanceTimersByTimeAsync(1500);
    const waiting = await (
      await call(`/runs/${created.run_id}`, 'GET', undefined, 'demo-south')
    ).json();
    await call(
      `/runs/${created.run_id}/inputs`,
      'POST',
      {
        interaction_id: waiting.interaction.interaction_id,
        plan_patch: { dimensions: ['region'] },
      },
      'demo-south',
    );
    await vi.advanceTimersByTimeAsync(1500);
    const completed = await (
      await call(`/runs/${created.run_id}`, 'GET', undefined, 'demo-south')
    ).json();
    expect(completed.status).toBe('succeeded');
    expect(
      completed.result.root_cause.contribution_rows.map((row: { label: string }) => row.label),
    ).toEqual(['Miền Nam']);
    expect(completed.result.root_cause.steps[0].sql).toContain('Miền Nam');
    expect(completed.result.root_cause.steps[0].sql).not.toContain('Miền Bắc');
  });
  it('waits for cost approval before marking root-cause steps complete or exposing evidence', async () => {
    const created = await (
      await call(
        '/sessions/demo-session-demo-marketing/runs',
        'POST',
        { question: 'Phân tích GMV toàn bộ danh mục', mode: 'root_cause' },
        'demo-marketing',
        'root-expensive',
      )
    ).json();
    await vi.advanceTimersByTimeAsync(1500);
    const plan = await (await call(`/runs/${created.run_id}`)).json();
    await call(`/runs/${created.run_id}/inputs`, 'POST', {
      interaction_id: plan.interaction.interaction_id,
      plan_patch: { dimensions: ['category'] },
    });
    await vi.advanceTimersByTimeAsync(1500);
    const waiting = await (await call(`/runs/${created.run_id}`)).json();
    expect(waiting.status).toBe('waiting_approval');
    expect(waiting.plan.every((step: { status: string }) => step.status === 'pending')).toBe(true);
    const evidenceId = `result-rc-${created.run_id}--category`;
    expect((await call(`/results/${encodeURIComponent(evidenceId)}`)).status).toBe(404);
    await call(
      `/approvals/${waiting.interaction.payload.approval_id}/decision`,
      'POST',
      { decision: 'approve' },
      'demo-admin',
      'allow-root',
    );
    await vi.advanceTimersByTimeAsync(1500);
    expect((await (await call(`/runs/${created.run_id}`)).json()).status).toBe('succeeded');
  });
  it('does not execute a root-cause plan for a simulated policy refusal', async () => {
    const created = await (
      await call(
        '/sessions/demo-session-demo-marketing/runs',
        'POST',
        { question: 'Phân tích lương', mode: 'root_cause' },
        'demo-marketing',
        'root-denied',
      )
    ).json();
    await vi.advanceTimersByTimeAsync(1500);
    const denied = await (await call(`/runs/${created.run_id}`)).json();
    expect(denied.result.sql_answer.status).toBe('permission_denied');
    expect(denied.plan).toEqual([]);
    expect(denied.result.root_cause).toBeUndefined();
  });
});
