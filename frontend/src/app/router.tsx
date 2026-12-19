import { Component, Suspense, lazy, type ErrorInfo, type ReactNode } from 'react';
import {
  createBrowserRouter,
  Navigate,
  Outlet,
  RouterProvider,
  useRouteError,
  Link,
  useLocation,
} from 'react-router-dom';
import { AppLayout } from './AppLayout';
import { canManageKnowledge, useAuth } from './auth';
import { canApprove } from '../features/approvals/approvalModel';
import { LoginPage } from '../features/identity/LoginPage';
import { Button, Empty, ErrorState, Loading, Notice } from '../components/ui';
import { legacyDestination, legacyRoutePaths } from './legacyRoutes';
const Chat = lazy(() => import('../features/chat/ChatPage').then((m) => ({ default: m.ChatPage })));
const RootCause = lazy(() =>
  import('../features/root-cause/RootCausePage').then((m) => ({ default: m.RootCausePage })),
);
const Reports = lazy(() =>
  import('../features/reports/ReportsPage').then((m) => ({ default: m.ReportsPage })),
);
const Knowledge = lazy(() =>
  import('../features/knowledge/KnowledgePage').then((m) => ({ default: m.KnowledgePage })),
);
const Approvals = lazy(() =>
  import('../features/approvals/ApprovalsPage').then((m) => ({ default: m.ApprovalsPage })),
);
const Observability = lazy(() => import('../features/observability/ObservabilityPage').then(m => ({ default: m.ObservabilityPage })));
const Evaluations = lazy(() =>
  import('../features/evaluations/EvaluationsPage').then((m) => ({ default: m.EvaluationsPage })),
);
function AuthGuard() {
  const { user, loading, error, retry } = useAuth();
  if (loading) return <Loading />;
  if (error)
    return (
      <div className="p-8">
        <ErrorState error={error} retry={retry} />
        <Link to="/login">Về trang chọn tài khoản</Link>
      </div>
    );
  if (!user) return <Navigate to="/login" replace />;
  return (
    <div key={user.id}>
      <Outlet />
    </div>
  );
}
function Access({ knowledge = false, approval = false }: { knowledge?: boolean; approval?: boolean }) {
  const { user } = useAuth();
  return user && (knowledge ? canManageKnowledge(user) : approval ? canApprove(user) : user.role === 'data_admin') ? (
    <Outlet />
  ) : (
    <Notice tone="error">Tài khoản hiện tại không có quyền mở trang này.</Notice>
  );
}
function RouteError() {
  const error = useRouteError();
  return (
    <div className="p-8">
      <ErrorState error={error} />
      <Link to="/chat">Về Hỏi đáp</Link>
    </div>
  );
}
function LegacyRedirect() {
  const { pathname, search, hash } = useLocation();
  const destination = legacyDestination(pathname);
  return destination ? (
    <Navigate to={{ pathname: destination, search, hash }} replace />
  ) : (
    <Empty
      title="Không tìm thấy trang"
      action={
        <Link className="btn btn-primary" to="/chat">
          Về Hỏi đáp
        </Link>
      }
    />
  );
}
const router = createBrowserRouter([
  { path: '/login', element: <LoginPage />, errorElement: <RouteError /> },
  ...legacyRoutePaths.map((path) => ({
    path,
    element: <LegacyRedirect />,
    errorElement: <RouteError />,
  })),
  {
    element: <AuthGuard />,
    errorElement: <RouteError />,
    children: [
      {
        element: <AppLayout />,
        children: [
          { index: true, element: <Navigate to="/chat" replace /> },
          { path: '/chat', element: <Chat /> },
          { path: '/chat/:sessionId', element: <Chat /> },
          { path: '/chat/:sessionId/root-cause', element: <RootCause /> },
          { path: '/reports', element: <Reports /> },
          {
            element: <Access knowledge />,
            children: [{ path: '/knowledge', element: <Knowledge /> }],
          },
          {
            element: <Access approval />,
            children: [{ path: '/approvals', element: <Approvals /> }],
          },
          {
            element: <Access />,
            children: [
              { path: '/evaluations', element: <Evaluations /> },
              { path: '/observability', element: <Observability /> },
            ],
          },
          {
            path: '*',
            element: (
              <Empty
                title="Không tìm thấy trang"
                action={
                  <Link className="btn btn-primary" to="/chat">
                    Về Hỏi đáp
                  </Link>
                }
              />
            ),
          },
        ],
      },
    ],
  },
]);
class RenderBoundary extends Component<{ children: ReactNode }, { failed: boolean }> {
  state = { failed: false };
  static getDerivedStateFromError() {
    return { failed: true };
  }
  componentDidCatch(_error: Error, _info: ErrorInfo) {
    /* Do not log user data. */
  }
  render() {
    return this.state.failed ? (
      <div className="p-8 space-y-4">
        <Notice tone="error">
          Không thể hiển thị trang. Vui lòng tải lại để khôi phục dữ liệu từ máy chủ.
        </Notice>
        <Button onClick={() => location.reload()}>Tải lại</Button>
      </div>
    ) : (
      this.props.children
    );
  }
}
export function AppRouter() {
  return (
    <RenderBoundary>
      <Suspense fallback={<Loading label="Đang mở trang…" />}>
        <RouterProvider router={router} />
      </Suspense>
    </RenderBoundary>
  );
}
