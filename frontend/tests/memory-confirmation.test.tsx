import { beforeEach, expect, it, vi } from 'vitest';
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
}));
vi.mock('../src/app/auth', () => ({ useAuth: () => ({ user: { id: 'u' } }) }));
vi.mock('../src/api/endpoints', () => ({ api: { input: mocks.input } }));

beforeEach(() => vi.clearAllMocks());

it.each([
  ['Cập nhật', 'replace'],
  ['Giữ nguyên', 'keep'],
] as const)(
  '%s submits an explicit decision for the current memory interaction',
  async (label, action) => {
    const run = {
      run_id: 'r',
      session_id: 's',
      status: 'waiting_input',
      result: null,
      interaction: {
        kind: 'memory_confirmation',
        interaction_id: 'i',
        payload: { question: 'Bạn đã có triệu đồng. Bạn muốn đổi sang đồng?' },
      },
      error: null,
    } as Run;
    type Node = { props?: { children?: unknown; onClick?: () => Promise<void> } };
    function find(value: unknown): Node | undefined {
      if (Array.isArray(value)) return value.map(find).find(Boolean);
      if (!value || typeof value !== 'object') return;
      const node = value as Node;
      if (node.props?.children === label && node.props.onClick) return node;
      return find(node.props?.children);
    }
    const button = find(RunProgress({ run }));
    expect(button).toBeDefined();
    await button!.props!.onClick!();
    expect(mocks.input).toHaveBeenCalledWith('r', {
      interaction_id: 'i',
      memory_action: action,
      answer: action === 'replace' ? 'Cập nhật sở thích.' : 'Giữ nguyên bộ nhớ.',
    });
    expect(mocks.invalidate.mock.calls.map(([args]) => args.queryKey)).toEqual([
      ['memories', 'u'],
      ['session', 'u', 's'],
      ['run', 'u', 'r'],
    ]);
  },
);
