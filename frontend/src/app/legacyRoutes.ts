import { matchPath } from 'react-router-dom';

// Keep previously shared links working while all navigation uses English URLs.
const legacyRoutes = [
  ['/dang-nhap', '/login'],
  ['/hoi-dap', '/chat'],
  ['/hoi-dap/:sessionId', '/chat/:sessionId'],
  ['/hoi-dap/:sessionId/phan-tich', '/chat/:sessionId/root-cause'],
  ['/bao-cao', '/reports'],
  ['/tri-thuc', '/knowledge'],
  ['/phe-duyet', '/approvals'],
  ['/danh-gia', '/evaluations'],
] as const;

export const legacyRoutePaths = legacyRoutes.map(([from]) => from);

export function legacyDestination(pathname: string): string | null {
  for (const [from, to] of legacyRoutes) {
    const match = matchPath({ path: from, end: true }, pathname);
    // Preserve the encoded segment, including IDs containing an escaped slash.
    if (match) return to.replace(':sessionId', () => pathname.split('/')[2]);
  }
  return null;
}
