import { describe, expect, it } from 'vitest';
import { legacyDestination } from '../src/app/legacyRoutes';

describe('previously shared URLs', () => {
  it.each([
    ['/dang-nhap', '/login'],
    ['/hoi-dap', '/chat'],
    ['/hoi-dap/session-1', '/chat/session-1'],
    ['/hoi-dap/session-1/phan-tich', '/chat/session-1/root-cause'],
    ['/bao-cao', '/reports'],
    ['/tri-thuc', '/knowledge'],
    ['/phe-duyet', '/approvals'],
    ['/danh-gia', '/evaluations'],
  ])('redirects %s to %s', (from, to) => {
    expect(legacyDestination(from)).toBe(to);
  });

  it('preserves encoded session IDs', () => {
    expect(legacyDestination('/hoi-dap/session%2Fone/phan-tich')).toBe(
      '/chat/session%2Fone/root-cause',
    );
    expect(legacyDestination('/hoi-dap/session%252Fone')).toBe('/chat/session%252Fone');
  });

  it('does not turn API paths or unrelated pages into chat URLs', () => {
    expect(legacyDestination('/api/v1/sessions/one')).toBeNull();
    expect(legacyDestination('/not-a-page')).toBeNull();
    expect(legacyDestination('/hoi-dap/one/not-a-page')).toBeNull();
  });
});
