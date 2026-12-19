import type { DemoUser, LoginRequest } from '../../api/contracts';

// Public fixture credentials for local development and explicit demo builds.
export const DEMO_PASSWORD = 'VietKet@2026';
const demoAccounts: Record<string, string> = {
  'demo-marketing': 'trang.nguyen@vietket.vn',
  'demo-south': 'nam.le@vietket.vn',
  'demo-admin': 'duc.vu@vietket.vn',
  'demo-hr': 'lan.tran@vietket.vn',
  'demo-north': 'quan.ly.bac@vietket.example',
  'demo-central': 'quan.ly.trung@vietket.example',
};

export function presetCredentials(account: DemoUser): LoginRequest {
  const username = account.username || account.id;
  const demoUsername = demoAccounts[account.id];
  const isKnownDemo =
    !!demoUsername && (!account.username || account.username.toLowerCase() === demoUsername);
  return {
    username,
    password:
      import.meta.env.MODE === 'demo' &&
      account.enabled !== false &&
      isKnownDemo
        ? DEMO_PASSWORD
        : '',
  };
}
