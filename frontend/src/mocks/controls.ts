import { resetMockData } from './server';

declare global {
  interface Window {
    vietketMock?: { reset: () => void };
  }
}

/** Installed before React mounts, exclusively when Vite runs in demo mode. */
export function installMockControls(): boolean {
  window.vietketMock = {
    reset() {
      resetMockData();
      // A new document clears query caches, active streams and stale session/run URLs.
      // The selected account remains in sessionStorage.
      window.location.assign('/chat');
    },
  };
  if (new URL(window.location.href).searchParams.get('resetMock') === '1') {
    window.vietketMock.reset();
    return true;
  }
  return false;
}
