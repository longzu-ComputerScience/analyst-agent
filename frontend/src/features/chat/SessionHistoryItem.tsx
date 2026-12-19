import { useEffect, useId, useRef, useState, type KeyboardEvent } from 'react';
import { LoaderCircle, MoreHorizontal, Pencil, Pin, PinOff, Trash2 } from 'lucide-react';
import type { Session } from '../../api/contracts';
import { formatDate } from '../../components/ui';

export function SessionHistoryItem({
  session,
  active,
  disabled,
  busy,
  onOpen,
  onPin,
  onRename,
  onDelete,
}: {
  session: Session;
  active: boolean;
  disabled: boolean;
  busy: boolean;
  onOpen: () => void;
  onPin: () => void;
  onRename: () => void;
  onDelete: () => void;
}) {
  const menuId = useId();
  const menu = useRef<HTMLDivElement>(null);
  const trigger = useRef<HTMLButtonElement>(null);
  const [expanded, setExpanded] = useState(false);
  useEffect(() => {
    if (!expanded) return;
    const close = () => menu.current?.hidePopover();
    window.addEventListener('resize', close);
    document.addEventListener('scroll', close, true);
    return () => {
      window.removeEventListener('resize', close);
      document.removeEventListener('scroll', close, true);
    };
  }, [expanded]);

  function openMenu() {
    const popover = menu.current!;
    if (popover.matches(':popover-open')) {
      popover.hidePopover();
      return;
    }
    const rect = trigger.current!.getBoundingClientRect();
    const width = Math.min(208, window.innerWidth - 16);
    const height = 136;
    popover.style.width = `${width}px`;
    popover.style.left = `${Math.max(8, Math.min(rect.right - width, window.innerWidth - width - 8))}px`;
    popover.style.top = `${
      rect.bottom + height + 8 <= window.innerHeight
        ? rect.bottom + 4
        : Math.max(8, rect.top - height - 4)
    }px`;
    popover.showPopover();
    popover.querySelector<HTMLButtonElement>('button')?.focus();
  }

  function choose(action: () => void) {
    menu.current?.hidePopover();
    action();
  }

  function navigateMenu(event: KeyboardEvent<HTMLDivElement>) {
    const items = Array.from(event.currentTarget.querySelectorAll<HTMLButtonElement>('button'));
    const index = items.indexOf(document.activeElement as HTMLButtonElement);
    let next: number;
    if (event.key === 'ArrowDown') next = (index + 1) % items.length;
    else if (event.key === 'ArrowUp') next = (index + items.length - 1) % items.length;
    else if (event.key === 'Home') next = 0;
    else if (event.key === 'End') next = items.length - 1;
    else if (event.key === 'Tab') {
      menu.current?.hidePopover();
      return;
    } else return;
    event.preventDefault();
    items[next].focus();
  }

  return (
    <div className={`session-row ${active ? 'active' : ''}`}>
      <button
        type="button"
        className="session-item"
        onClick={onOpen}
        disabled={disabled}
        aria-current={active ? 'page' : undefined}
      >
        <strong>{session.title || 'Hội thoại mới'}</strong>
        <small>
          {session.pinned && <Pin size={12} aria-label="Đã ghim" />}
          {formatDate(session.updated_at || session.created_at)}
        </small>
      </button>
      <button
        ref={trigger}
        type="button"
        className="session-menu-trigger"
        aria-label={`Tùy chọn cuộc trò chuyện: ${session.title}`}
        aria-haspopup="menu"
        aria-expanded={expanded}
        aria-controls={menuId}
        disabled={disabled}
        onClick={openMenu}
      >
        {busy ? <LoaderCircle size={17} className="animate-spin" /> : <MoreHorizontal size={18} />}
      </button>
      <div
        ref={menu}
        id={menuId}
        popover="auto"
        className="session-context-menu"
        role="menu"
        aria-label={`Thao tác với ${session.title}`}
        onKeyDown={navigateMenu}
        onToggle={(event) => setExpanded(event.currentTarget.matches(':popover-open'))}
      >
        <button type="button" role="menuitem" onClick={() => choose(onPin)}>
          {session.pinned ? <PinOff size={17} /> : <Pin size={17} />}
          {session.pinned ? 'Bỏ ghim' : 'Ghim'}
        </button>
        <button type="button" role="menuitem" onClick={() => choose(onRename)}>
          <Pencil size={17} /> Đổi tên
        </button>
        <button
          type="button"
          role="menuitem"
          className="session-delete-action"
          onClick={() => choose(onDelete)}
        >
          <Trash2 size={17} /> Xóa
        </button>
      </div>
    </div>
  );
}
