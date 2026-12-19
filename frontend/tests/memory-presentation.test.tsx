import { createElement } from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { beforeEach, expect, it, vi } from 'vitest';
import { MemoryDialog } from '../src/features/memories/MemoryDialog';
import type { Memory } from '../src/api/contracts';

const mocks = vi.hoisted(() => ({
  items: [] as Memory[],
  editing: null as Memory | null,
  stateIndex: 0,
}));
vi.mock('react', async (importOriginal) => ({
  ...(await importOriginal<typeof import('react')>()),
  useState: (initial: unknown) => {
    const index = mocks.stateIndex++;
    return [
      index === 0 ? mocks.editing : index === 1 ? mocks.editing?.value_safe || '' : initial,
      vi.fn(),
    ];
  },
}));
vi.mock('@tanstack/react-query', () => ({
  useQuery: () => ({ data: mocks.items }),
  useQueryClient: () => ({ invalidateQueries: vi.fn() }),
}));
vi.mock('../src/app/auth', () => ({ useAuth: () => ({ user: { id: 'u' } }) }));

beforeEach(() => {
  mocks.editing = null;
  mocks.stateIndex = 0;
  mocks.items = [
    ['response_tone', 'friendly'],
    ['response_length', 'concise'],
    ['response_language', 'en'],
    ['presentation.examples', 'Ưu tiên ví dụ ngắn.'],
  ].map(([key, value_safe]) => ({
    id: key,
    key,
    value_safe,
    version: 1,
    updated_at: '2026-11-06T00:00:00Z',
    expires_at: null,
  }));
});

it('shows readable style labels and the complete natural-language preference', () => {
  const html = renderToStaticMarkup(createElement(MemoryDialog, { onClose: vi.fn() }));
  for (const label of [
    'Giọng văn',
    'Thân thiện',
    'Độ dài câu trả lời',
    'Ngắn gọn',
    'Ngôn ngữ trả lời',
    'Tiếng Anh',
    'Sở thích cách trả lời',
    'Ưu tiên ví dụ ngắn.',
  ]) {
    expect(html).toContain(label);
  }
  expect(html).not.toContain('presentation.examples');
});

it('edits style through supported options and natural-language notes with the API length limit', () => {
  mocks.editing = mocks.items[0];
  let html = renderToStaticMarkup(createElement(MemoryDialog, { onClose: vi.fn() }));
  expect(html).toContain('<select');
  expect(html).toContain('value="formal"');
  expect(html).toContain('Trang trọng');
  mocks.stateIndex = 0;
  mocks.editing = mocks.items[3];
  html = renderToStaticMarkup(createElement(MemoryDialog, { onClose: vi.fn() }));
  expect(html).toContain('<textarea');
  expect(html).toContain('maxLength="300"');
  expect(html).toContain('Ưu tiên ví dụ ngắn.');
});
