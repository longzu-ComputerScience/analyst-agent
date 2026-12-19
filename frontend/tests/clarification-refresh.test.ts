import { expect, it, vi } from 'vitest';
import { RunProgress } from '../src/components/analysis';
import type { Run } from '../src/api/contracts';
const mocks = vi.hoisted(() => ({
  invalidate: vi.fn().mockResolvedValue(undefined),
  input: vi.fn().mockResolvedValue({}),
}));
vi.mock('react', async (importOriginal) => ({
  ...(await importOriginal<typeof import('react')>()),
  useState: () => ['', vi.fn()],
  useEffect: vi.fn(),
}));
vi.mock('@tanstack/react-query', () => ({
  useQueryClient: () => ({ invalidateQueries: mocks.invalidate }),
  useQuery: vi.fn(),
}));
vi.mock('../src/app/auth', () => ({ useAuth: () => ({ user: { id: 'u' } }) }));
vi.mock('../src/api/endpoints', () => ({ api: { input: mocks.input } }));

it('shows step narration only for the active run and removes it on completion', () => {
  const run = { run_id: 'r', mode: 'chat', status: 'running' } as Run;
  const step = { event_id: '1', type: 'node.started', run_id: 'r', node: 'semantic_answer',
    payload_safe: { progress: 'Tra cứu định nghĩa để đối chiếu.' } };
  const events = [step,
    { ...step, event_id: '2', type: 'node.completed', node: 'semantic_answer.completed' },
    { ...step, event_id: '3', node: 'semantic_answer.compose', payload_safe: { progress: 'Mình sẽ đối chiếu nguồn.' } },
    { ...step, run_id: 'other', payload_safe: { progress: 'Other run' } }];
  const render = (status: Run['status']) => JSON.stringify(RunProgress({ run: { ...run, status }, events }));
  expect(render('running')).toContain(step.payload_safe.progress);
  expect(render('running')).toMatch(/Tra cứu định nghĩa để đối chiếu.*Đã xong.*Tra cứu kho tri thức.*Mình sẽ đối chiếu nguồn.*Đang chạy.*Đối chiếu nguồn/);
  expect(render('running')).not.toContain('Other run');
  expect(render('succeeded')).not.toContain(step.payload_safe.progress);
});

it('keeps the progress card and dismisses approval details when processing resumes', () => {
  const run = { run_id: 'r', mode: 'chat', interaction: { kind: 'approval',
    payload: { reason: 'NEEDS_APPROVAL' } } } as Run;
  const events = [{ event_id: '1', run_id: 'r', node: 'execute_sql', type: 'node.started',
    payload_safe: { progress: 'SQL_STEP' } }];
  const render = (status: Run['status']) => JSON.stringify(RunProgress({ run: { ...run, status }, events }));
  expect(render('waiting_approval')).toContain('NEEDS_APPROVAL');
  expect(render('queued')).not.toContain('NEEDS_APPROVAL');
  expect(render('running')).not.toContain('NEEDS_APPROVAL');
  expect(render('running')).toMatch(/progress-card.*progress-line.*SQL_STEP/);
});

it('shows the current SQL operation and stops the light sweep when its parent finishes', () => {
  const run = { run_id: 'r', mode: 'chat', status: 'running' } as Run;
  const event = (node: string, type = 'node.started') => ({ run_id: 'r', event_id: node, node, type });
  const events = [event('execute_sql.explain')];
  const render = () => JSON.stringify(RunProgress({ run, events }));
  expect(render()).toMatch(/running-step-label.*EXPLAIN.*Ước tính chi phí/);
  events.push(event('execute_sql.authorize'));
  expect(render()).toMatch(/running-step-label.*authorize/);
  events.push(event('execute_sql.select'));
  expect(render()).toMatch(/running-step-label.*SELECT/);
  events.push(event('execute_sql.completed', 'node.completed'));
  expect(render()).not.toContain('running-step-label');
  expect(render()).toMatch(/Đã xong.*SELECT/);
});

it('reloads session messages before refreshing a resumed clarification run', async () => {
  const run = {
    run_id: 'r',
    session_id: 's',
    status: 'waiting_input',
    result: null,
    interaction: { kind: 'clarification', interaction_id: 'i', payload: { question: 'Kỳ nào?' } },
    error: null,
  } as Run;
  const tree = RunProgress({ run });
  type Node = {
    type?: unknown;
    props?: { children?: unknown; onSubmit?: (e: { preventDefault: () => void }) => Promise<void> };
  };
  function findForm(value: unknown): Node | undefined {
    if (Array.isArray(value)) return value.map(findForm).find(Boolean);
    if (!value || typeof value !== 'object') return;
    const node = value as Node;
    return node.type === 'form' ? node : findForm(node.props?.children);
  }
  await findForm(tree)!.props!.onSubmit!({ preventDefault: vi.fn() });
  expect(mocks.invalidate.mock.calls.map(([args]) => args.queryKey)).toEqual([
    ['session', 'u', 's'],
    ['run', 'u', 'r'],
  ]);
});
