import { describe, expect, it } from 'vitest';
import { chatTimeline, preferRunSnapshot } from '../src/features/chat/chatTimeline';
import type { Message, Run } from '../src/api/contracts';

const message = (id: string, role: Message['role'], text: string): Message => ({
  id,
  role,
  content_safe: text,
  run_id: 'r',
  created_at: id,
});
const run = (status: Run['status'], text: string): Run => ({
  run_id: 'r',
  session_id: 's',
  request_id: 'req',
  status,
  question: 'Original',
  result: { assistant_message: { kind: 'app_help', answer_text: text } },
  interaction: null,
  error: null,
});
describe('conversation timeline', () => {
  it('hides cached data when either terminal snapshot reports expiry', () => {
    const visible = run('succeeded', 'Final');
    const expired = { ...visible, result: { insight_report_status: 'expired' as const } };
    for (const [persisted, live] of [[expired, visible], [visible, expired]]) {
      const items = chatTimeline([message('1', 'user', 'Original'), message('2', 'assistant', 'Final')], [persisted], live);
      expect(items[1].answerRun?.result?.insight_report_status).toBe('expired');
      expect(items[1].content_safe).toContain('hết hạn');
    }
  });
  it('keeps a completed session answer when an older live clarification arrives late', () => {
    expect(
      preferRunSnapshot(run('succeeded', 'Final'), run('waiting_input', 'Which period?'))?.status,
    ).toBe('succeeded');
    const items = chatTimeline(
      [
        message('1', 'user', 'Original'),
        message('2', 'assistant', 'Which period?'),
        message('3', 'user', 'September'),
        message('4', 'assistant', 'Final'),
      ],
      [run('succeeded', 'Final')],
      run('waiting_input', 'Which period?'),
    );
    expect(items).toHaveLength(4);
    expect(items[3].answerRun?.status).toBe('succeeded');
  });
  it('keeps clarification messages and attaches rich result only to the final assistant', () => {
    const messages = [
      message('1', 'user', 'Original'),
      message('2', 'assistant', 'Which period?'),
      message('3', 'user', 'September'),
      message('4', 'assistant', 'Final'),
    ];
    const items = chatTimeline(messages, [run('succeeded', 'Final')]);
    expect(items.map((m) => m.content_safe)).toEqual(messages.map((m) => m.content_safe));
    expect(items[1].answerRun).toBeUndefined();
    expect(items[3].answerRun?.run_id).toBe('r');
  });
  it('adds a live answer once while the session snapshot is stale', () => {
    const items = chatTimeline([message('1', 'user', 'Original')], [], run('succeeded', 'New'));
    expect(items.map((m) => m.content_safe)).toEqual(['Original', 'New']);
  });
  it('does not overwrite an old clarification with a resumed pending result', () => {
    const items = chatTimeline(
      [
        message('1', 'user', 'Original'),
        message('2', 'assistant', 'Which period?'),
        message('3', 'user', 'September'),
      ],
      [],
      run('queued', 'Which period?'),
    );
    expect(items).toHaveLength(3);
    expect(items[1].answerRun).toBeUndefined();
  });
  it('retains plain messages with no run snapshot and deduplicates hydrated/live answers', () => {
    const items = chatTimeline(
      [message('1', 'user', 'Original'), message('2', 'assistant', 'Final')],
      [run('succeeded', 'Final')],
      run('succeeded', 'Final'),
    );
    expect(items).toHaveLength(2);
    expect(chatTimeline([message('2', 'assistant', 'Fallback')], [])[0].content_safe).toBe(
      'Fallback',
    );
  });
});
