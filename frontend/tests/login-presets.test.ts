import { afterEach, describe, expect, it, vi } from 'vitest';
import { presetCredentials } from '../src/features/identity/demoCredentials';
import { demoUsers } from '../src/mocks/server';

afterEach(() => vi.unstubAllEnvs());

describe('sample account credentials', () => {
  it('fills all six fixture passwords only in demo mode', () => {
    vi.stubEnv('MODE', 'demo');
    vi.stubEnv('DEV', true);
    expect(demoUsers).toHaveLength(6);
    for (const account of demoUsers) {
      expect(presetCredentials(account)).toEqual({
        username: account.username,
        password: 'VietKet@2026',
      });
    }
  });

  it('keeps manual password entry when development calls the real API', () => {
    vi.stubEnv('MODE', 'development');
    vi.stubEnv('DEV', true);
    for (const account of demoUsers) expect(presetCredentials(account).password).toBe('');
  });

  it('fills sample credentials in a built demo', () => {
    vi.stubEnv('DEV', false);
    vi.stubEnv('MODE', 'demo');
    expect(presetCredentials(demoUsers[0]).password).toBe('VietKet@2026');
  });

  it('keeps manual password entry in a production API build', () => {
    vi.stubEnv('DEV', false);
    vi.stubEnv('MODE', 'production');
    expect(presetCredentials(demoUsers[0]).password).toBe('');
  });

  it('does not fill a fixture password for an unknown or mismatched account', () => {
    vi.stubEnv('DEV', true);
    expect(presetCredentials({ ...demoUsers[0], id: 'employee-real' }).password).toBe('');
    expect(presetCredentials({ ...demoUsers[0], username: 'employee@example.com' })).toEqual({
      username: 'employee@example.com',
      password: '',
    });
    expect(presetCredentials({ ...demoUsers[0], enabled: false }).password).toBe('');
  });
});
