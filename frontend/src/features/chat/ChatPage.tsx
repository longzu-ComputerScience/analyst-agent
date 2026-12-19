import { useEffect, useMemo, useRef, useState } from 'react';
import { useInfiniteQuery, useQuery, useQueryClient } from '@tanstack/react-query';
import { useNavigate, useParams, useSearchParams } from 'react-router-dom';
import { ArrowDown, ArrowUp, History, MessageSquarePlus, Sparkles } from 'lucide-react';
import { api } from '../../api/endpoints';
import { ApiError, newKey } from '../../api/client';
import type { Run, Session } from '../../api/contracts';
import { chatTimeline, preferRunSnapshot } from './chatTimeline';
import { ConversationNavigator } from './ConversationNavigator';
import { SessionHistoryItem } from './SessionHistoryItem';
import { SessionActionDialog } from './SessionActionDialog';
import { useAuth } from '../../app/auth';
import { terminal, useRun } from '../../app/useRun';
import { AnswerView, RunProgress } from '../../components/analysis';
import {
  Badge,
  Button,
  Empty,
  ErrorState,
  Loading,
  Modal,
  PageHeader,
  SearchBox,
} from '../../components/ui';

const suggestions = [
  'Phân tích GMV theo danh mục trong quý 3/2026',
  'So sánh tỷ lệ hủy đơn theo kênh bán',
  'Tổng hợp GMV trên toàn bộ danh mục',
];
export function ChatPage() {
  const { user } = useAuth();
  const { sessionId } = useParams();
  const navigate = useNavigate();
  const [params] = useSearchParams();
  const client = useQueryClient();
  const [question, setQuestion] = useState('');
  const [search, setSearch] = useState('');
  const [history, setHistory] = useState(false);
  const [sending, setSending] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const [historyError, setHistoryError] = useState<unknown>(null);
  const [pinning, setPinning] = useState<string | null>(null);
  const pinPending = useRef(false);
  const [action, setAction] = useState<{ kind: 'rename' | 'delete'; session: Session } | null>(
    null,
  );
  const ticket = useRef<{ body: string; key: string; sessionId: string } | null>(null);
  const conversation = useRef<HTMLElement>(null);
  const followLatest = useRef(true);
  const liveRuns = useRef(new Set<string>());
  const revealedAnswers = useRef(new Set<string>());
  const [awayFromEnd, setAwayFromEnd] = useState(false);
  const sessions = useInfiniteQuery({
    queryKey: ['sessions', user!.id],
    queryFn: ({ pageParam, signal }) => api.sessions(pageParam, signal),
    initialPageParam: undefined as string | undefined,
    getNextPageParam: (p) => (Array.isArray(p) ? undefined : p.next_cursor || undefined),
    retry: false,
  });
  const session = useQuery({
    queryKey: ['session', user!.id, sessionId],
    queryFn: ({ signal }) => api.session(sessionId!, signal),
    enabled: !!sessionId,
    staleTime: 0,
    retry: false,
  });
  const allSessions = (
    sessions.data?.pages.flatMap((p) => (Array.isArray(p) ? p : p.items)) || []
  ).filter((s) => !s.report_only);
  const runId =
    params.get('run') ||
    session.data?.active_run_id ||
    session.data?.messages?.filter((m) => m.run_id).at(-1)?.run_id;
  const run = useRun(runId);
  const currentRun = preferRunSnapshot(
    session.data?.runs?.find((r) => r.run_id === runId),
    run.data,
  );
  useEffect(() => {
    if (currentRun && !terminal(currentRun)) liveRuns.current.add(currentRun.run_id);
  }, [currentRun?.run_id, currentRun?.status]);
  useEffect(() => {
    setQuestion('');
    setError(null);
    setHistory(false);
  }, [sessionId]);
  useEffect(() => {
    if (run.data && terminal(run.data)) {
      void client.invalidateQueries({ queryKey: ['session', user!.id, sessionId] });
      void client.invalidateQueries({ queryKey: ['sessions', user!.id] });
    }
  }, [run.data?.status, runId, user!.id, sessionId, client]);
  useEffect(() => {
    followLatest.current = true;
    setAwayFromEnd(false);
  }, [sessionId]);
  useEffect(() => {
    const element = conversation.current;
    if (element && followLatest.current) {
      element.scrollTo({ top: element.scrollHeight, behavior: 'instant' });
    }
  }, [sessionId, runId, session.data, run.data, run.events.length]);
  function startNew() {
    // An unsent conversation is local UI state. POST /sessions happens in send().
    ticket.current = null;
    setQuestion('');
    setError(null);
    setHistory(false);
    navigate('/chat');
  }
  async function togglePin(item: Session) {
    if (pinPending.current) return;
    pinPending.current = true;
    setPinning(item.session_id);
    setHistoryError(null);
    try {
      await api.updateSession(item.session_id, { pinned: !item.pinned });
      await client.invalidateQueries({ queryKey: ['sessions', user!.id] });
      await client.invalidateQueries({ queryKey: ['session', user!.id, item.session_id] });
    } catch (cause) {
      setHistoryError(cause);
    } finally {
      pinPending.current = false;
      setPinning(null);
    }
  }
  function openAction(kind: 'rename' | 'delete', item: Session) {
    setHistory(false);
    setHistoryError(null);
    setAction({ kind, session: item });
  }
  async function afterDelete(id: string) {
    if (ticket.current?.sessionId === id) ticket.current = null;
    if (sessionId === id) startNew();
    await client.cancelQueries({ queryKey: ['session', user!.id, id] });
    client.removeQueries({ queryKey: ['session', user!.id, id] });
    const deletedRuns = (query: { queryKey: readonly unknown[]; state: { data: unknown } }) =>
      query.queryKey[0] === 'run' &&
      query.queryKey[1] === user!.id &&
      (query.state.data as Run | undefined)?.session_id === id;
    await client.cancelQueries({ predicate: deletedRuns });
    client.removeQueries({ predicate: deletedRuns });
    await Promise.all([
      client.invalidateQueries({ queryKey: ['sessions', user!.id] }),
      client.invalidateQueries({ queryKey: ['approvals'] }),
    ]);
  }
  async function send() {
    const trimmed = question.trim();
    if (!trimmed || sending) return;
    setSending(true);
    setError(null);
    try {
      let target = sessionId;
      if (!target && ticket.current?.body === trimmed) target = ticket.current.sessionId;
      if (!target) {
        const created = await api.createSession();
        target = created.session_id;
      }
      if (!ticket.current || ticket.current.body !== trimmed || ticket.current.sessionId !== target)
        ticket.current = { body: trimmed, sessionId: target, key: newKey() };
      const created = await api.createRun(
        target,
        { question: trimmed, mode: 'chat' },
        ticket.current.key,
      );
      liveRuns.current.add(created.run_id);
      ticket.current = null;
      followLatest.current = true;
      setAwayFromEnd(false);
      setQuestion('');
      await client.invalidateQueries({ queryKey: ['sessions', user!.id] });
      await client.invalidateQueries({ queryKey: ['session', user!.id, target] });
      navigate(`/chat/${encodeURIComponent(target)}?run=${encodeURIComponent(created.run_id)}`);
    } catch (e) {
      setError(e);
    } finally {
      setSending(false);
    }
  }
  const sessionList = (
    <div className="session-panel">
      <Button className="w-full" variant="secondary" busy={sending} onClick={startNew}>
        <MessageSquarePlus size={17} />
        Hỏi đáp mới
      </Button>
      <SearchBox value={search} onChange={setSearch} placeholder="Tìm phiên hội thoại" />
      {historyError != null && <ErrorState error={historyError} />}
      {sessions.isPending ? (
        <Loading />
      ) : sessions.error ? (
        <ErrorState
          error={sessions.error}
          retry={() => {
            void sessions.refetch();
          }}
        />
      ) : (
        <div className="session-list">
          <p className="eyebrow px-3 pt-2">Hội thoại của bạn</p>
          {allSessions
            .filter((s) => s.title.toLocaleLowerCase('vi').includes(search.toLocaleLowerCase('vi')))
            .sort(
              (a, b) =>
                Number(!!b.pinned) - Number(!!a.pinned) ||
                Date.parse(b.updated_at || b.created_at) - Date.parse(a.updated_at || a.created_at),
            )
            .map((s) => (
              <SessionHistoryItem
                key={s.session_id}
                session={s}
                active={s.session_id === sessionId}
                disabled={sending || !!pinning}
                busy={pinning === s.session_id}
                onOpen={() => {
                  navigate(`/chat/${encodeURIComponent(s.session_id)}`);
                  setHistory(false);
                }}
                onPin={() => {
                  void togglePin(s);
                }}
                onRename={() => openAction('rename', s)}
                onDelete={() => openAction('delete', s)}
              />
            ))}
          {!allSessions.length && <Empty title="Chưa có hội thoại" />}
          {sessions.hasNextPage && (
            <Button
              variant="ghost"
              busy={sessions.isFetchingNextPage}
              onClick={() => {
                void sessions.fetchNextPage();
              }}
            >
              Tải thêm phiên
            </Button>
          )}
        </div>
      )}
      <div className="session-note">
        <Sparkles size={18} />
        <p>Kết quả theo vai trò và phạm vi của tài khoản hiện tại.</p>
      </div>
    </div>
  );
  const messages = useMemo(
    () => chatTimeline(session.data?.messages || [], session.data?.runs || [], run.data),
    [session.data, run.data],
  );
  const active = !!currentRun && !terminal(currentRun);
  const runAccessDenied = run.error instanceof ApiError && [403, 404].includes(run.error.status);
  return (
    <>
      <PageHeader
        title="Hỏi đáp"
        description="Truy vấn & Trợ lý dữ liệu thương mại"
        actions={
          <>
            <Badge tone="primary">Phân tích có bằng chứng</Badge>
            <Button variant="secondary" className="history-toggle" onClick={() => setHistory(true)}>
              <History size={17} />
              Lịch sử
            </Button>
          </>
        }
      />
      <div className="chat-layout">
        <aside className="desktop-history">{sessionList}</aside>
        <div className="chat-column">
          <div className="conversation-panel">
            <section
              ref={conversation}
              className="conversation card"
              aria-label="Nội dung hội thoại"
              tabIndex={0}
              onScroll={(event) => {
                const element = event.currentTarget;
                followLatest.current =
                  element.scrollHeight - element.scrollTop - element.clientHeight < 80;
                setAwayFromEnd(!followLatest.current);
              }}
            >
              {(session.isPending || (session.isFetching && !session.isFetchedAfterMount)) && sessionId ? (
                <Loading />
              ) : session.error ? (
                <ErrorState
                  error={session.error}
                  retry={() => {
                    void session.refetch();
                  }}
                />
              ) : !runId && !messages.length ? (
                <div className="chat-welcome">
                  <div className="welcome-icon">
                    <Sparkles size={32} />
                  </div>
                  <h2>Bắt đầu từ một câu hỏi</h2>
                  <p>
                    Khám phá dữ liệu bằng tiếng Việt.
                    <br />
                    Theo dõi SQL, nguồn và bằng chứng cho từng kết quả.
                  </p>
                  <div className="suggestion-list">
                    {suggestions.map((text) => (
                      <button key={text} onClick={() => setQuestion(text)}>
                        {text}
                        <ArrowUp size={16} />
                      </button>
                    ))}
                  </div>
                </div>
              ) : (
                <div className="chat-timeline">
                  {messages.map((message) => (
                    <article
                      key={
                        message.answerRun ? `${message.run_id}:${message.content_safe}` : message.id
                      }
                      id={`message-${message.id}`}
                      className={`chat-message ${message.role}`}
                      aria-label={message.role === 'user' ? 'Bạn' : 'Trợ lý Việt Kết'}
                    >
                      {message.role === 'user' ? (
                        <div className="question-bubble">{message.content_safe}</div>
                      ) : runAccessDenied && message.run_id === runId ? (
                        <ErrorState error={run.error} />
                      ) : message.answerRun ? (
                        <AnswerView
                          run={message.answerRun}
                          animate={
                            liveRuns.current.has(message.answerRun.run_id) &&
                            !revealedAnswers.current.has(
                              `${message.run_id}:${message.content_safe}`,
                            )
                          }
                          onTextComplete={() =>
                            revealedAnswers.current.add(`${message.run_id}:${message.content_safe}`)
                          }
                          onTextProgress={() => {
                            const element = conversation.current;
                            if (element && followLatest.current)
                              element.scrollTo({ top: element.scrollHeight, behavior: 'instant' });
                          }}
                          onRootCause={() =>
                            navigate(
                              `/chat/${encodeURIComponent(message.answerRun!.session_id)}/root-cause?sourceRun=${encodeURIComponent(message.answerRun!.run_id)}`,
                            )
                          }
                        />
                      ) : (
                        <div className="answer-body">
                          <div className="flex gap-2 items-center">
                            <div className="assistant-mark">VK</div>
                            <span className="font-semibold">Trợ lý Việt Kết</span>
                          </div>
                          <p className="answer-text">{message.content_safe}</p>
                        </div>
                      )}
                    </article>
                  ))}
                  {run.isPending && runId && !currentRun ? (
                    <Loading label="Đang tải lượt xử lý…" />
                  ) : run.error ? (
                    <ErrorState
                      error={run.error}
                      retry={() => {
                        void run.refetch();
                      }}
                    />
                  ) : currentRun ? (
                    <>
                      {(!terminal(currentRun) || currentRun.status === 'failed') && (
                        <RunProgress
                          run={currentRun}
                          events={run.events}
                          connection={run.connection}
                        />
                      )}
                      {currentRun.status === 'cancelled' && (
                        <Empty
                          title="Lượt xử lý đã dừng"
                          description="Bạn có thể gửi câu hỏi mới trong phiên này."
                        />
                      )}
                    </>
                  ) : null}
                </div>
              )}
            </section>
            <ConversationNavigator
              messages={messages}
              container={conversation}
              onJump={() => {
                followLatest.current = false;
                setAwayFromEnd(true);
              }}
            />
            {awayFromEnd && (
              <Button
                className="jump-to-latest"
                variant="secondary"
                onClick={() => {
                  followLatest.current = true;
                  setAwayFromEnd(false);
                  const element = conversation.current;
                  element?.scrollTo({
                    top: element.scrollHeight,
                    behavior: window.matchMedia('(prefers-reduced-motion: reduce)').matches
                      ? 'instant'
                      : 'smooth',
                  });
                }}
              >
                <ArrowDown size={16} />
                Về tin mới nhất
              </Button>
            )}
          </div>
          {error != null && <ErrorState error={error} />}
          <form
            className="composer card"
            onSubmit={(e) => {
              e.preventDefault();
              void send();
            }}
          >
            <textarea
              aria-label="Câu hỏi phân tích"
              placeholder="Bạn muốn tìm hiểu điều gì từ dữ liệu?"
              value={question}
              maxLength={8000}
              rows={2}
              disabled={active || sending}
              onChange={(e) => setQuestion(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === 'Enter' && !e.shiftKey && !e.nativeEvent.isComposing) {
                  e.preventDefault();
                  void send();
                }
              }}
            />
            <div className="composer-footer">
              <span>
                {active
                  ? 'Chờ lượt hiện tại hoàn tất hoặc bấm Dừng.'
                  : 'Enter để gửi · Shift + Enter để xuống dòng'}{' '}
                {question.length > 7000 ? `${question.length}/8.000` : ''}
              </span>
              <Button
                type="submit"
                aria-label="Gửi câu hỏi"
                disabled={!question.trim() || active || !!session.error}
                busy={sending}
              >
                Gửi
                <ArrowUp size={17} />
              </Button>
            </div>
          </form>
          <p className="composer-note">
            Kiểm tra bằng chứng và giới hạn dữ liệu trước khi sử dụng kết luận.
          </p>
        </div>
      </div>
      {history && (
        <Modal title="Lịch sử hội thoại" drawer onClose={() => setHistory(false)}>
          {sessionList}
        </Modal>
      )}
      {action && (
        <SessionActionDialog
          key={`${action.session.session_id}:${action.kind}`}
          session={action.session}
          kind={action.kind}
          onClose={() => setAction(null)}
          onSaved={async () => {
            await Promise.all([
              client.invalidateQueries({ queryKey: ['sessions', user!.id] }),
              client.invalidateQueries({
                queryKey: ['session', user!.id, action.session.session_id],
              }),
            ]);
          }}
          onDeleted={() => afterDelete(action.session.session_id)}
        />
      )}
    </>
  );
}
