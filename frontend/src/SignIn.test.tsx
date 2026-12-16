import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { App } from './App';
import { configureAuth, signIn, signOut } from './api/auth';
import { HEALTH, jsonResponse, KNOWLEDGE } from './test/fixtures';

const HOSTED = { ...HEALTH, auth: { mode: 'cognito', region: 'us-east-1', client_id: 'client-123' } };
const USER_ID = 'u-6f1c2d3e-0000-4abc-8def-123456789abc';
const TOKENS = { AccessToken: 'access-1', RefreshToken: 'refresh-1', ExpiresIn: 3600 };

type Call = { url: string; init?: RequestInit };

function stubHosted(cognito: Array<[number, object]>, knowledgeStatus: 200 | 401 = 200) {
  const calls: Call[] = [];
  vi.stubGlobal(
    'fetch',
    vi.fn(async (url: string, init?: RequestInit) => {
      calls.push({ url, init });
      if (url.startsWith('https://cognito-idp.')) {
        const [status, body] = cognito.shift() ?? [500, {}];
        return jsonResponse(status, body);
      }
      if (url.endsWith('/api/health')) return jsonResponse(200, HOSTED);
      const headers = new Headers(init?.headers);
      if (headers.get('X-Coach-Auth') !== 'Bearer access-1') {
        return jsonResponse(401, {
          error: { code: 'UNAUTHORIZED', message: 'Sign in to use Holiday Helper.' },
        });
      }
      if (url.endsWith('/api/me')) return jsonResponse(200, { user_id: USER_ID });
      if (url.endsWith('/knowledge')) {
        return knowledgeStatus === 200
          ? jsonResponse(200, KNOWLEDGE)
          : jsonResponse(401, { error: { code: 'UNAUTHORIZED', message: 'Sign in again.' } });
      }
      return jsonResponse(404, {});
    }),
  );
  return calls;
}

describe('hosted Holiday Helper sign-in', () => {
  beforeEach(() => {
    sessionStorage.clear();
    configureAuth(null);
  });

  it('signs in, sets a new password and opens the gift list', async () => {
    const user = userEvent.setup();
    const calls = stubHosted([
      [200, { ChallengeName: 'NEW_PASSWORD_REQUIRED', Session: 'sess-1' }],
      [200, { AuthenticationResult: TOKENS }],
    ]);
    render(<App />);

    await user.type(await screen.findByLabelText('Email'), 'jordan@example.com');
    await user.type(screen.getByLabelText('Password'), 'Temp#Pass1');
    await user.click(screen.getByRole('button', { name: 'Sign in' }));
    await user.type(await screen.findByLabelText('New password'), 'MyNewPass1');
    await user.click(screen.getByRole('button', { name: 'Set password and continue' }));

    expect(
      await screen.findByRole('heading', { name: 'Who are we shopping for today?' }),
    ).toBeInTheDocument();
    const cognito = calls.filter((c) => c.url.startsWith('https://cognito-idp.us-east-1'));
    expect(JSON.parse(String(cognito[0]!.init!.body))).toMatchObject({
      ClientId: 'client-123',
      AuthFlow: 'USER_PASSWORD_AUTH',
      AuthParameters: { USERNAME: 'jordan@example.com', PASSWORD: 'Temp#Pass1' },
    });
    expect(JSON.parse(String(cognito[1]!.init!.body))).toMatchObject({
      ChallengeName: 'NEW_PASSWORD_REQUIRED',
      Session: 'sess-1',
      ChallengeResponses: { USERNAME: 'jordan@example.com', NEW_PASSWORD: 'MyNewPass1' },
    });
    expect(JSON.parse(localStorage.getItem('holiday-helper:user')!)).toEqual({
      userId: USER_ID,
      name: 'jordan@example.com',
    });
  });

  it('shows sign-in when a returning user session has lapsed', async () => {
    localStorage.setItem(
      'holiday-helper:user',
      JSON.stringify({ userId: USER_ID, name: 'jordan@example.com' }),
    );
    stubHosted([], 401);
    render(<App />);
    expect(
      await screen.findByRole('heading', { name: 'Sign in to Holiday Helper' }),
    ).toBeInTheDocument();
    expect(localStorage.getItem('holiday-helper:user')).toBeNull();
  });

  it('shows a plain message for a wrong password', async () => {
    const user = userEvent.setup();
    stubHosted([[400, { __type: 'NotAuthorizedException', message: 'Incorrect username or password.' }]]);
    render(<App />);
    await user.type(await screen.findByLabelText('Email'), 'jordan@example.com');
    await user.type(screen.getByLabelText('Password'), 'wrong');
    await user.click(screen.getByRole('button', { name: 'Sign in' }));
    expect(await screen.findByRole('alert')).toHaveTextContent(/don.t match/);
  });

  it('sends the token on API calls after sign-in', async () => {
    const calls = stubHosted([[200, { AuthenticationResult: TOKENS }]]);
    configureAuth({ region: 'us-east-1', clientId: 'client-123' });
    expect(await signIn('jordan@example.com', 'Pass1word')).toEqual({ kind: 'signed-in' });
    const { getKnowledge } = await import('./api/client');
    await getKnowledge(USER_ID);
    const call = calls.find((c) => c.url.endsWith('/knowledge'))!;
    expect(new Headers(call.init?.headers).get('X-Coach-Auth')).toBe('Bearer access-1');
    signOut();
    configureAuth(null);
  });
});