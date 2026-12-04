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

export class AuthError extends Error {
  constructor(message: string, readonly code?: 'invalid-credentials') {
    super(message);
  }
}

function sendCredentials(action: 'login' | 'register', email: string, password: string, signal: AbortSignal) {
  return fetch(`/api/v1/auth/${action}`, {
    signal,
    cache: 'no-store',
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ email, password }),
  });
}

export async function register(email: string, password: string): Promise<Account> {
  const response = await sendCredentials('register', email, password, AbortSignal.timeout(10_000));
  if (response.status === 409) throw new AuthError('An account already exists for this email.');
  if (response.status === 422) {
    const { detail }: { detail: unknown } = await response.json();
    throw new AuthError(typeof detail === 'string' ? detail : 'Enter a valid email address.');
  }
  if (!response.ok) throw new AuthError('Account creation is unavailable. Try again.');
  return response.json();
}

export async function signIn(email: string, password: string): Promise<AuthSession> {
  const startedAt = Date.now();
  const options = { signal: AbortSignal.timeout(10_000), cache: 'no-store' } as const;
  const login = await sendCredentials('login', email, password, options.signal);

  if (login.status === 401) throw new AuthError('Email or password is incorrect.', 'invalid-credentials');
  if (login.status === 422) throw new AuthError('Check your email and password.');
  if (!login.ok) throw new AuthError('Sign-in is unavailable. Try again.');

  const { access_token: accessToken, expires_in: expiresIn }: LoginResponse = await login.json();
  const expiresAt = startedAt + expiresIn * 1000;
  const profile = await fetch('/api/v1/auth/me', {
    ...options,
    headers: { Authorization: `Bearer ${accessToken}` },
  });

  if (Date.now() >= expiresAt) throw new AuthError('Your session expired. Sign in again.');
  if (profile.status === 401) throw new AuthError('Sign-in could not be verified. Try again.');
  if (!profile.ok) throw new AuthError('Sign-in is unavailable. Try again.');

  const account: Account = await profile.json();
  return { accessToken, expiresAt, account };
}
