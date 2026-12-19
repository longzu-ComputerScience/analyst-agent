import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { installMockControls } from '../src/mocks/controls';

beforeEach(() => {
  const data = new Map<string, string>();
  vi.stubGlobal('localStorage', {
    getItem: (key: string) => data.get(key) ?? null,
    setItem: (key: string, value: string) => data.set(key, value),
  });
  vi.stubGlobal('window', {
    location: { href: 'http://localhost:5173/chat', assign: vi.fn() },
  });
});
afterEach(() => vi.unstubAllGlobals());

describe('mock reset entry points', () => {
  it('registers the console command without resetting on ordinary page loads', () => {
    const save = vi.spyOn(localStorage, 'setItem');
    expect(installMockControls()).toBe(false);
    expect(save).not.toHaveBeenCalled();
    expect(window.location.assign).not.toHaveBeenCalled();
    window.vietketMock!.reset();
    expect(save).toHaveBeenCalledOnce();
    expect(window.location.assign).toHaveBeenCalledWith('/chat');
  });
  it('consumes the one-time reset URL and navigates away from it before rendering', () => {
    window.location.href = 'http://localhost:5173/approvals?resetMock=1';
    expect(installMockControls()).toBe(true);
    expect(window.location.assign).toHaveBeenCalledWith('/chat');
    const data = JSON.parse(localStorage.getItem('vietket.synthetic-ui.v2')!);
    expect(data.approvals[0].status).toBe('pending');
    expect(data.memories['demo-admin']).toHaveLength(1);
  });
});
