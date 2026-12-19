import type { Message, Run } from '../../api/contracts';

export interface TimelineMessage extends Message {
  answerRun?: Run;
}

export function preferRunSnapshot(persisted?: Run, live?: Run): Run | undefined {
  if (live?.result?.insight_report_status === 'expired') return live;
  // Terminal runs cannot resume; a late poll must not revive an old clarification.
  return persisted && ['succeeded', 'failed', 'cancelled'].includes(persisted.status)
    ? persisted
    : live || persisted;
}

export function chatTimeline(messages: Message[], runs: Run[], live?: Run): TimelineMessage[] {
  const items: TimelineMessage[] = messages.map((message) => ({ ...message }));
  const snapshots = new Map(runs.map((run) => [run.run_id, run]));
  if (live) snapshots.set(live.run_id, preferRunSnapshot(snapshots.get(live.run_id), live)!);
  for (const run of snapshots.values()) {
    if (!items.some((m) => m.run_id === run.run_id && m.role === 'user') && run.question) {
      items.push({
        id: `question-${run.run_id}`,
        role: 'user',
        run_id: run.run_id,
        content_safe: run.question,
        created_at: run.created_at || '',
      });
    }
    // A resumed run may still contain its previous clarification snapshot.
    if (!['succeeded', 'failed', 'waiting_input'].includes(run.status)) continue;
    const expired = run.result?.insight_report_status === 'expired';
    const text = expired ? 'Kết quả đã hết hạn.' :
      run.result?.assistant_message?.answer_text || run.result?.sql_answer?.answer_text;
    if (!text) continue;
    let lastUser = -1,
      lastAnswer = -1;
    items.forEach((message, index) => {
      if (message.run_id !== run.run_id) return;
      if (message.role === 'user') lastUser = index;
      else lastAnswer = index;
    });
    if (lastAnswer > lastUser && (items[lastAnswer].content_safe === text || expired)) {
      if (expired) items[lastAnswer].content_safe = text;
      items[lastAnswer].answerRun = run;
    } else if (run === live) {
      items.push({
        id: `answer-${run.run_id}`,
        role: 'assistant',
        run_id: run.run_id,
        content_safe: text,
        created_at: '',
        answerRun: run,
      });
    }
  }
  return items;
}
