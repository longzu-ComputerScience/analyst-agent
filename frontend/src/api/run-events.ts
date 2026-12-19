import { API_BASE, ApiError, checkResponse, headersForRequest, IS_DEMO } from './client';
import type { RunEvent } from './contracts';

export interface SseFrame {
  id?: string;
  event: string;
  data: string;
}
export class SseDecoder {
  private buffer = '';
  push(chunk: string): SseFrame[] {
    this.buffer += chunk;
    if (this.buffer.length > 1_048_576) throw new Error('Sự kiện vượt giới hạn kích thước.');
    const frames: SseFrame[] = [];
    let boundary: RegExpExecArray | null;
    while ((boundary = /\r?\n\r?\n/.exec(this.buffer))) {
      const raw = this.buffer.slice(0, boundary.index);
      this.buffer = this.buffer.slice(boundary.index + boundary[0].length);
      const frame: SseFrame = { event: 'message', data: '' };
      const lines: string[] = [];
      for (const line of raw.split(/\r?\n/)) {
        if (line.startsWith(':')) continue;
        const pos = line.indexOf(':');
        const key = pos < 0 ? line : line.slice(0, pos);
        const value = pos < 0 ? '' : line.slice(pos + 1).replace(/^ /, '');
        if (key === 'id' && !value.includes('\0')) frame.id = value;
        if (key === 'event') frame.event = value;
        if (key === 'data') lines.push(value);
      }
      if (lines.length) {
        frame.data = lines.join('\n');
        frames.push(frame);
      }
    }
    return frames;
  }
}
const sleep = (ms: number, signal: AbortSignal) =>
  new Promise<void>((resolve, reject) => {
    if (signal.aborted) return reject(new DOMException('Aborted', 'AbortError'));
    const done = () => {
      signal.removeEventListener('abort', abort);
      resolve();
    };
    const timer = setTimeout(done, ms);
    const abort = () => {
      clearTimeout(timer);
      reject(new DOMException('Aborted', 'AbortError'));
    };
    signal.addEventListener('abort', abort, { once: true });
  });
export async function followRun(
  runId: string,
  options: {
    signal: AbortSignal;
    cursor?: string;
    onEvent: (event: RunEvent) => void;
    onConnection: (message: string | null) => void;
    onSnapshot: () => void;
  },
) {
  let cursor = options.cursor;
  let failures = 0;
  const seen = new Set<string>();
  while (!options.signal.aborted) {
    try {
      if (IS_DEMO) {
        const { mockEvents } = await import('../mocks/server');
        await mockEvents(runId, options.signal, options.onEvent);
        return;
      }
      const headers = headersForRequest(undefined, false);
      headers.set('Accept', 'text/event-stream');
      if (cursor) headers.set('Last-Event-ID', cursor);
      const response = await fetch(`${API_BASE}/runs/${encodeURIComponent(runId)}/events`, {
        headers,
        signal: options.signal,
      });
      await checkResponse(response);
      if (!response.headers.get('content-type')?.includes('text/event-stream') || !response.body)
        throw new Error('Máy chủ chưa cung cấp luồng sự kiện hợp lệ.');
      const reader = response.body.getReader();
      const textDecoder = new TextDecoder();
      const parser = new SseDecoder();
      options.onConnection(null);
      try {
        while (!options.signal.aborted) {
          const { value, done } = await reader.read();
          if (done) break;
          for (const frame of parser.push(textDecoder.decode(value, { stream: true }))) {
            if (frame.id && seen.has(frame.id)) continue;
            const payload = JSON.parse(frame.data) as Omit<RunEvent, 'type' | 'event_id'>;
            if (payload.run_id !== runId) continue;
            options.onEvent({ ...payload, type: frame.event, event_id: frame.id || '' });
            if (frame.id) {
              cursor = frame.id;
              seen.add(frame.id);
            }
            if (seen.size > 2000) seen.delete(seen.values().next().value!);
            failures = 0;
          }
        }
      } finally {
        await reader.cancel().catch(() => {});
        reader.releaseLock();
      }
      throw new Error('Luồng tiến trình đã ngắt.');
    } catch (error) {
      if (options.signal.aborted) return;
      if (error instanceof ApiError && [401, 403, 404].includes(error.status)) {
        options.onConnection(error.message);
        return;
      }
      if (error instanceof ApiError && error.code === 'EVENT_CURSOR_EXPIRED') {
        cursor = undefined;
        seen.clear();
        options.onSnapshot();
      }
      failures++;
      options.onConnection('Đang nối lại tiến trình. Trạng thái vẫn được cập nhật từ máy chủ.');
      if (failures >= 6) {
        options.onSnapshot();
        return;
      }
      await sleep(Math.min(1000 * 2 ** (failures - 1), 15000), options.signal).catch(() => {});
    }
  }
}
