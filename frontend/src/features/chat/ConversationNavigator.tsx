import { useEffect, useState, type RefObject } from 'react';
import type { TimelineMessage } from './chatTimeline';

export function ConversationNavigator({
  messages,
  container,
  onJump,
}: {
  messages: TimelineMessage[];
  container: RefObject<HTMLElement | null>;
  onJump: () => void;
}) {
  const turns = messages.filter((message) => message.role === 'user');
  const [active, setActive] = useState<string>();
  const [preview, setPreview] = useState<string>();
  useEffect(() => {
    const root = container.current;
    if (!root) return;
    const update = () => {
      const boundary = root.getBoundingClientRect().top + root.clientHeight * 0.35;
      let current = turns[0]?.id;
      for (const turn of turns) {
        const element = document.getElementById(`message-${turn.id}`);
        if (element && element.getBoundingClientRect().top <= boundary) current = turn.id;
      }
      setActive(current);
    };
    update();
    root.addEventListener('scroll', update, { passive: true });
    return () => root.removeEventListener('scroll', update);
  }, [messages, container]);
  const selected = messages.findIndex((message) => message.id === preview);
  const previewIndex = turns.findIndex((turn) => turn.id === preview);
  const next = messages[selected + 1];
  if (!turns.length) return null;
  return (
    <nav
      className="conversation-navigator"
      aria-label="Đi tới câu hỏi"
      onMouseLeave={() => {
        if (!document.activeElement?.matches(':focus-visible')) setPreview(undefined);
      }}
    >
      <div className="conversation-ticks">
        {turns.map((turn, index) => (
          <button
            key={turn.id}
            aria-label={`Câu ${index + 1}: ${turn.content_safe}`}
            aria-current={active === turn.id ? 'location' : undefined}
            data-proximity={
              previewIndex < 0 ? undefined : Math.min(3, Math.abs(index - previewIndex))
            }
            onMouseEnter={() => setPreview(turn.id)}
            onFocus={() => setPreview(turn.id)}
            onBlur={() => setPreview(undefined)}
            onKeyDown={(event) => {
              const offset = event.key === 'ArrowDown' ? 1 : event.key === 'ArrowUp' ? -1 : 0;
              if (!offset) return;
              event.preventDefault();
              const buttons = event.currentTarget.parentElement?.querySelectorAll('button');
              buttons?.[Math.max(0, Math.min(turns.length - 1, index + offset))]?.focus();
            }}
            onClick={() => {
              onJump();
              const root = container.current;
              const element = document.getElementById(`message-${turn.id}`);
              if (root && element)
                root.scrollTo({
                  top:
                    root.scrollTop +
                    element.getBoundingClientRect().top -
                    root.getBoundingClientRect().top -
                    24,
                  behavior: window.matchMedia('(prefers-reduced-motion: reduce)').matches
                    ? 'instant'
                    : 'smooth',
                });
            }}
          >
            <span />
          </button>
        ))}
      </div>
      {selected >= 0 && (
        <div className="conversation-preview" aria-hidden="true">
          <strong>{messages[selected].content_safe}</strong>
          <p>{next?.role === 'assistant' ? next.content_safe : 'Đang chờ câu trả lời…'}</p>
        </div>
      )}
    </nav>
  );
}
