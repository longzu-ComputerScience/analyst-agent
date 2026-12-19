import { createContext, useContext, useState, type ReactNode } from 'react';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { api } from '../api/endpoints';
import { ApiError, setIdentity } from '../api/client';
import type { DemoUser, LoginRequest } from '../api/contracts';

const AuthContext = createContext<{
  user: DemoUser | null;
  users: DemoUser[];
  loading: boolean;
  error: unknown;
  selectUser: (id: string | null) => void;
  login: (input: LoginRequest) => Promise<void>;
  retry: () => void;
} | null>(null);
export function AuthProvider({ children }: { children: ReactNode }) {
  const queryClient = useQueryClient();
  const [selected, setSelected] = useState<string | null>(() => {
    const id = sessionStorage.getItem('vietket.demo-user');
    setIdentity(id);
    return id;
  });
  const usersQuery = useQuery({
    queryKey: ['demo-users'],
    queryFn: ({ signal }) => api.users(signal),
    staleTime: 60_000,
    retry: false,
  });
  const users = (usersQuery.data || []).filter((u) => u.enabled !== false);
  const user = users.find((u) => u.id === selected) || null;
  const commitIdentity = (id: string | null) => {
    setIdentity(id);
    void queryClient.cancelQueries({ predicate: (q) => q.queryKey[0] !== 'demo-users' });
    queryClient.removeQueries({ predicate: (q) => q.queryKey[0] !== 'demo-users' });
    if (id) sessionStorage.setItem('vietket.demo-user', id);
    else sessionStorage.removeItem('vietket.demo-user');
    setSelected(id);
  };
  const selectUser = (id: string | null) => {
    if (id && !users.some((u) => u.id === id)) return;
    commitIdentity(id);
  };
  const login = async (input: LoginRequest) => {
    const response = await api.login(input);
    if (!response.user?.id || response.user.enabled === false)
      throw new ApiError(401, 'INVALID_CREDENTIALS', 'Tài khoản hoặc mật khẩu không chính xác.');
    queryClient.setQueryData<DemoUser[]>(['demo-users'], (cached = []) => [
      response.user,
      ...cached.filter((account) => account.id !== response.user.id),
    ]);
    commitIdentity(response.user.id);
  };
  return (
    <AuthContext.Provider
      value={{
        user,
        users,
        loading: usersQuery.isPending,
        error: usersQuery.error,
        selectUser,
        login,
        retry: () => {
          void usersQuery.refetch();
        },
      }}
    >
      {children}
    </AuthContext.Provider>
  );
}
export function useAuth() {
  const auth = useContext(AuthContext);
  if (!auth) throw new Error('Missing AuthProvider');
  return auth;
}
export const roleLabel: Record<DemoUser['role'], string> = {
  marketing_analyst: 'Chuyên viên phân tích',
  regional_manager: 'Quản lý khu vực',
  data_admin: 'Quản trị dữ liệu',
  hr_staff: 'Chuyên viên nhân sự',
};
export const scopeLabel = (scope: string) =>
  ({
    all: 'Toàn quốc',
    north: 'Miền Bắc',
    central: 'Miền Trung',
    south: 'Miền Nam',
    hr: 'Nhân sự',
  })[scope] || scope;
export function canManageKnowledge(user: DemoUser) {
  return user.role === 'data_admin' || !!user.scopes?.includes('knowledge:write');
}
