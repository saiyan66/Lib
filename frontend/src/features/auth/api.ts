type Account = {
  id: string;
  email: string;
};

type LoginResponse = {
  access_token: string;
  expires_in: number;
};

export type AuthSession = {
  accessToken: string;
  expiresAt: number;
  account: Account;
};

export class SignInError extends Error {}

export async function signIn(email: string, password: string): Promise<AuthSession> {
  const startedAt = Date.now();
  const options = { signal: AbortSignal.timeout(10_000), cache: 'no-store' } as const;
  const login = await fetch('/api/v1/auth/login', {
    ...options,
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ email, password }),
  });

  if (login.status === 401) throw new SignInError('Email or password is incorrect.');
  if (login.status === 422) throw new SignInError('Check your email and password.');
  if (!login.ok) throw new SignInError('Sign-in is unavailable. Try again.');

  const { access_token: accessToken, expires_in: expiresIn }: LoginResponse = await login.json();
  const expiresAt = startedAt + expiresIn * 1000;
  const profile = await fetch('/api/v1/auth/me', {
    ...options,
    headers: { Authorization: `Bearer ${accessToken}` },
  });

  if (Date.now() >= expiresAt) throw new SignInError('Your session expired. Sign in again.');
  if (profile.status === 401) throw new SignInError('Sign-in could not be verified. Try again.');
  if (!profile.ok) throw new SignInError('Sign-in is unavailable. Try again.');

  const account: Account = await profile.json();
  return { accessToken, expiresAt, account };
}
