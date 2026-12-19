import {
  API_BASE,
  checkResponse,
  getIdentity,
  getIdentityVersion,
  headersForRequest,
  IS_DEMO,
} from './client';
import DOMPurify from 'dompurify';

export async function reportHtml(id: string, signal?: AbortSignal): Promise<string> {
  const epoch = getIdentityVersion();
  let html: string;
  let policy: string | null = null;
  if (IS_DEMO) {
    const { mockReportHtml } = await import('../mocks/server');
    html = await mockReportHtml(id, getIdentity());
  } else {
    const headers = headersForRequest(undefined, false);
    headers.set('Accept', 'text/html');
    const response = await fetch(`${API_BASE}/reports/${encodeURIComponent(id)}/html`, {
      headers,
      signal,
    });
    await checkResponse(response);
    html = await response.text();
    policy = response.headers.get('Content-Security-Policy');
  }
  const css = html.match(/<style>([\s\S]*?)<\/style>/i)?.[1];
  const styleHash = policy?.match(/(?:^|;)\s*style-src\s+'(sha256-[A-Za-z0-9+/]{43}=)'\s*(?:;|$)/)?.[1];
  let verifiedStyle = false;
  if (css && styleHash && globalThis.crypto?.subtle) {
    const digest = await crypto.subtle.digest('SHA-256', new TextEncoder().encode(css));
    verifiedStyle = `sha256-${btoa(String.fromCharCode(...new Uint8Array(digest)))}` === styleHash;
  }
  if (epoch !== getIdentityVersion() || signal?.aborted)
    throw new DOMException('Aborted', 'AbortError');
  const sanitized = DOMPurify.sanitize(html, {
    WHOLE_DOCUMENT: true,
    FORBID_TAGS: ['script', 'iframe', 'object', 'embed', 'form', 'link', 'base', 'style', 'meta'],
    FORBID_ATTR: ['src', 'srcset', 'href', 'xlink:href', 'action', 'style', 'poster', 'background'],
  });
  if (!verifiedStyle) return sanitized;
  // Reattach only the stylesheet pinned by the report API after stripping all page styles.
  const head = '<meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">' +
    `<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src '${styleHash}'">` +
    `<style>${css}</style></head>`;
  return sanitized.replace('</head>', () => head);
}
export function downloadHtml(html: string, name: string) {
  const url = URL.createObjectURL(new Blob(['\uFEFF', html], { type: 'text/html;charset=utf-8' }));
  const link = document.createElement('a');
  link.href = url;
  link.download = name;
  link.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}
