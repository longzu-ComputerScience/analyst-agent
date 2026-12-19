import React from 'react';
import ReactDOM from 'react-dom/client';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { AuthProvider } from './app/auth';
import { AppRouter } from './app/router';
import { IS_DEMO } from './api/client';
import './styles/index.css';

async function start() {
  if (IS_DEMO) {
    const { installMockControls } = await import('./mocks/controls');
    if (installMockControls()) return;
  }
  const client = new QueryClient({
    defaultOptions: {
      queries: { retry: false, staleTime: 15_000, refetchOnWindowFocus: true },
      mutations: { retry: false },
    },
  });
  ReactDOM.createRoot(document.getElementById('root')!).render(
    <React.StrictMode>
      <QueryClientProvider client={client}>
        <AuthProvider>
          <AppRouter />
        </AuthProvider>
      </QueryClientProvider>
    </React.StrictMode>,
  );
}

void start();
