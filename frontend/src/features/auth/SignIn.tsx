import { useEffect, useRef, useState, type FormEvent } from 'react';
import { signIn, SignInError, type AuthSession } from './api';

export function SignIn() {
  const [session, setSession] = useState<AuthSession | null>(null);
  const [pending, setPending] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const heading = useRef<HTMLHeadingElement>(null);
  const emailInput = useRef<HTMLInputElement>(null);
  const wasSignedIn = useRef(false);

  useEffect(() => {
    if (!session) {
      if (wasSignedIn.current) emailInput.current?.focus();
      wasSignedIn.current = false;
      return;
    }

    wasSignedIn.current = true;
    heading.current?.focus();

    const timer = window.setTimeout(() => {
      setSession(null);
      setError('Your session expired. Sign in again.');
    }, Math.max(0, session.expiresAt - Date.now()));

    return () => window.clearTimeout(timer);
  }, [session]);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);

    setPending(true);
    setError(null);
    try {
      setSession(await signIn(String(form.get('email')), String(form.get('password'))));
    } catch (error) {
      setError(error instanceof SignInError ? error.message : 'Sign-in is unavailable. Try again.');
    } finally {
      setPending(false);
    }
  }

  return (
    <section className="sign-in-card" aria-labelledby="sign-in-heading">
      <h2 id="sign-in-heading" ref={heading} tabIndex={session ? -1 : undefined}>
        {session ? 'Signed in' : 'Sign in'}
      </h2>
      {session ? (
        <>
          <p className="account-email">{session.account.email}</p>
          <button type="button" onClick={() => setSession(null)}>
            Sign out
          </button>
        </>
      ) : (
        <>
          {error && <p className="sign-in-error" role="alert">{error}</p>}
          <form className="sign-in-form" aria-busy={pending} onSubmit={submit}>
            <label htmlFor="email">Email</label>
            <input
              id="email"
              ref={emailInput}
              name="email"
              type="text"
              inputMode="email"
              autoComplete="username"
              required
              disabled={pending}
            />
            <label htmlFor="password">Password</label>
            <input
              id="password"
              name="password"
              type="password"
              autoComplete="current-password"
              required
              disabled={pending}
            />
            <button type="submit" disabled={pending}>
              {pending ? 'Signing in…' : 'Sign in'}
            </button>
          </form>
        </>
      )}
    </section>
  );
}
