import { useEffect, useRef, useState } from 'react';
import { matchPath, NavLink, Outlet, useLocation, useNavigate } from 'react-router-dom';
import { useQuery } from '@tanstack/react-query';
import {
  Activity,
  BookOpen,
  Brain,
  ChevronDown,
  ClipboardCheck,
  FileText,
  FlaskConical,
  LogOut,
  Menu,
  MessageSquare,
  PanelLeftClose,
  PanelLeftOpen,
  X,
} from 'lucide-react';
import { api } from '../api/endpoints';
import { canManageKnowledge, roleLabel, scopeLabel, useAuth } from './auth';
import { MemoryDialog } from '../features/memories/MemoryDialog';
import { BrandMark } from '../components/BrandMark';
import { Button, Modal } from '../components/ui';
import { canApprove } from '../features/approvals/approvalModel';

const links = [
  { to: '/chat', label: 'Hỏi đáp', icon: MessageSquare, access: 'all' },
  { to: '/reports', label: 'Báo cáo', icon: FileText, access: 'all' },
  { to: '/knowledge', label: 'Tri thức', icon: BookOpen, access: 'knowledge' },
  { to: '/approvals', label: 'Phê duyệt', icon: ClipboardCheck, access: 'approval' },
  { to: '/observability', label: 'Giám sát Agent', icon: Activity, access: 'admin' },
  { to: '/evaluations', label: 'Đánh giá', icon: FlaskConical, access: 'admin' },
];
export function AppLayout() {
  const { user, selectUser } = useAuth();
  const navigate = useNavigate();
  const location = useLocation();
  const isChat =
    location.pathname === '/chat' || !!matchPath('/chat/:sessionId', location.pathname);
  const [collapsed, setCollapsed] = useState(false);
  const [mobileOpen, setMobileOpen] = useState(false);
  const [menu, setMenu] = useState(false);
  const [memory, setMemory] = useState(false);
  const [confirmLogout, setConfirmLogout] = useState(false);
  const menuRef = useRef<HTMLDivElement>(null);
  const [smallScreen, setSmallScreen] = useState(
    () => window.matchMedia('(max-width: 767px)').matches,
  );
  useEffect(() => {
    const media = window.matchMedia('(max-width: 767px)');
    const change = () => {
      setSmallScreen(media.matches);
      setMobileOpen(false);
    };
    media.addEventListener('change', change);
    return () => media.removeEventListener('change', change);
  }, []);
  const health = useQuery({
    queryKey: ['health'],
    queryFn: ({ signal }) => api.health(signal),
    refetchInterval: 30_000,
    retry: false,
  });
  useEffect(() => {
    setMobileOpen(false);
    setMenu(false);
  }, [location.pathname]);
  useEffect(() => {
    const close = (e: MouseEvent) => {
      if (!menuRef.current?.contains(e.target as Node)) setMenu(false);
    };
    const escape = (e: KeyboardEvent) => {
      if (e.key === 'Escape') {
        setMenu(false);
        setMobileOpen(false);
      }
    };
    document.addEventListener('click', close);
    document.addEventListener('keydown', escape);
    return () => {
      document.removeEventListener('click', close);
      document.removeEventListener('keydown', escape);
    };
  }, []);
  if (!user) return null;
  function logout() {
    selectUser(null);
    navigate('/login');
  }
  return (
    <div className={`app-shell ${collapsed ? 'sidebar-collapsed' : ''}`}>
      <header className="app-header">
        <div className="flex items-center gap-3">
          <button
            className="icon-button desktop-toggle"
            aria-label={collapsed ? 'Mở rộng thanh bên' : 'Thu gọn thanh bên'}
            onClick={() => setCollapsed((v) => !v)}
          >
            {collapsed ? <PanelLeftOpen size={21} /> : <PanelLeftClose size={21} />}
          </button>
          <button
            className="icon-button mobile-toggle"
            aria-label="Mở điều hướng"
            onClick={() => setMobileOpen(true)}
          >
            <Menu size={22} />
          </button>
          <NavLink to="/chat" className="brand">
            <BrandMark className="brand-icon" />
            <span>
              Việt Kết <span className="brand-light">Analytics</span>
            </span>
          </NavLink>
        </div>
        <div className="user-menu-container" ref={menuRef}>
          <button
            className="user-button"
            aria-label={`Tài khoản: ${user.display_name}`}
            aria-expanded={menu}
            aria-controls="account-menu"
            onClick={() => setMenu((v) => !v)}
          >
            <div className="user-summary">
              <strong>{user.display_name}</strong>
              <small>
                {roleLabel[user.role]} · {scopeLabel(user.region_scope)}
              </small>
            </div>
            <span className="avatar">
              {user.display_name
                .split(' ')
                .slice(-2)
                .map((v) => v[0])
                .join('')}
            </span>
            <ChevronDown size={16} />
          </button>
          {menu && (
            <div id="account-menu" className="account-menu">
              <div className="account-info">
                <strong>{user.display_name}</strong>
                <p>{roleLabel[user.role]}</p>
                <small>Phạm vi: {scopeLabel(user.region_scope)}</small>
              </div>
              <button
                onClick={() => {
                  setMemory(true);
                  setMenu(false);
                }}
              >
                <Brain size={17} />
                Bộ nhớ cá nhân
              </button>
              <button
                className="text-error"
                onClick={() => {
                  setMenu(false);
                  setConfirmLogout(true);
                }}
              >
                <LogOut size={17} />
                Đăng xuất
              </button>
            </div>
          )}
        </div>
      </header>
      {mobileOpen && (
        <button
          className="sidebar-backdrop"
          aria-label="Đóng điều hướng"
          onClick={() => setMobileOpen(false)}
        />
      )}
      <aside
        aria-hidden={smallScreen && !mobileOpen}
        inert={smallScreen && !mobileOpen}
        className={`app-sidebar ${mobileOpen ? 'mobile-open' : ''}`}
      >
        <div className="mobile-sidebar-title">
          <strong>Điều hướng</strong>
          <button
            className="icon-button"
            aria-label="Đóng điều hướng"
            onClick={() => setMobileOpen(false)}
          >
            <X size={20} />
          </button>
        </div>
        <nav>
          {links
            .filter(
              (link) =>
                link.access === 'all' ||
                (link.access === 'approval' ? canApprove(user) :
                  link.access === 'admin' ? user.role === 'data_admin' : canManageKnowledge(user)),
            )
            .map(({ to, label, icon: Icon }) => (
              <NavLink
                key={to}
                to={to}
                title={collapsed ? label : undefined}
                className={({ isActive }) => `nav-item ${isActive ? 'active' : ''}`}
              >
                <Icon size={20} />
                <span>{label}</span>
              </NavLink>
            ))}
        </nav>
        <div className="sidebar-footer">
          <span className={`status-dot ${health.isSuccess ? 'online' : ''}`} />
          <span>
            {health.isSuccess
              ? 'Hệ thống sẵn sàng'
              : health.isPending
                ? 'Đang kết nối…'
                : 'Chưa thể kết nối'}
          </span>
        </div>
      </aside>
      <div className={`app-main${isChat ? ' chat-main' : ''}`}>
        <div className="mobile-identity">
          <strong>{user.display_name}</strong>
          <span>
            {roleLabel[user.role]} · {scopeLabel(user.region_scope)}
          </span>
        </div>
        <main>
          <Outlet />
        </main>
        {!isChat && (
          <footer className="app-footer">
            Việt Kết Analytics <span>Nhóm 24 · SE373</span>
          </footer>
        )}
      </div>
      {memory && <MemoryDialog onClose={() => setMemory(false)} />}
      {confirmLogout && (
        <Modal
          title="Xác nhận đăng xuất"
          onClose={() => setConfirmLogout(false)}
          footer={
            <>
              <Button type="button" variant="secondary" onClick={() => setConfirmLogout(false)}>
                Hủy
              </Button>
              <Button
                type="button"
                variant="danger"
                onClick={() => {
                  setConfirmLogout(false);
                  logout();
                }}
              >
                Đăng xuất
              </Button>
            </>
          }
        >
          <p>
            Bạn có chắc chắn muốn đăng xuất khỏi tài khoản <strong>{user.display_name}</strong>{' '}
            không?
          </p>
        </Modal>
      )}
    </div>
  );
}
