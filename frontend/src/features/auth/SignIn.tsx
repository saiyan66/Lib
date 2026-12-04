import { useEffect, useRef, useState, type FormEvent } from 'react';
import { AuthError, signIn, type AuthSession } from './api';
import { CreateAccount } from './CreateAccount';
import { GoogleSignIn } from './GoogleSignIn';

export function SignIn() {
  const [session, setSession] = useState<AuthSession | null>(null);
  const [pending, setPending] = useState(false);
  const [error, setError] = useState<AuthError | null>(null);
  const [creatingAccount, setCreatingAccount] = useState(false);
  const [accountCreated, setAccountCreated] = useState(false);
  const [email, setEmail] = useState('');
  const heading = useRef<HTMLHeadingElement>(null);
  const emailInput = useRef<HTMLInputElement>(null);
  const restoreEmailFocus = useRef(false);

  useEffect(() => {
    if (!session) {
      if (!creatingAccount && restoreEmailFocus.current) {
        emailInput.current?.focus();
        restoreEmailFocus.current = false;
      }
      return;
    }

    restoreEmailFocus.current = true;
    heading.current?.focus();

    const timer = window.setTimeout(() => {
      setSession(null);
      setError(new AuthError('Your session expired. Sign in again.'));
    }, Math.max(0, session.expiresAt - Date.now()));

    return () => window.clearTimeout(timer);
  }, [session, creatingAccount]);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);

    setPending(true);
    setError(null);
    setAccountCreated(false);
    try {
      setSession(await signIn(String(form.get('email')), String(form.get('password'))));
    } catch (error) {
      setError(error instanceof AuthError ? error : new AuthError('Sign-in is unavailable. Try again.'));
    } finally {
      setPending(false);
    }
  }

  function openRegistration() {
    setEmail(emailInput.current?.value ?? email);
    setError(null);
    setAccountCreated(false);
    setCreatingAccount(true);
  }

  function returnToSignIn(email: string, created: boolean) {
    restoreEmailFocus.current = true;
    setEmail(email);
    setAccountCreated(created);
    setCreatingAccount(false);
  }

  if (creatingAccount) {
    return <CreateAccount
      initialEmail={email}
      onCreated={(email) => returnToSignIn(email, true)}
      onBack={(email) => returnToSignIn(email, false)}
    />;
  }

  const showCreateAccountInAlert = error?.code === 'invalid-credentials';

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
          {accountCreated && <p id="account-created" role="status">Account created. Sign in to continue.</p>}
          {error && (
            <div className="sign-in-error">
              <p role="alert">{error.message}</p>
              {showCreateAccountInAlert && (
                <button type="button" className="auth-switch" onClick={openRegistration}>Create account</button>
              )}
            </div>
          )}
          <form className="sign-in-form" aria-busy={pending} onSubmit={submit}>
            <label htmlFor="email">Email</label>
            <input
              id="email"
              ref={emailInput}
              name="email"
              type="text"
              inputMode="email"
              autoComplete="username"
              defaultValue={email}
              aria-describedby={accountCreated ? 'account-created' : undefined}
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
          {!pending && <GoogleSignIn onSignedIn={setSession} />}
          {!showCreateAccountInAlert && (
            <p>
              <button type="button" className="auth-switch" disabled={pending} onClick={openRegistration}>
                Create account
              </button>
            </p>
          )}
        </>
      )}
    </section>
  );
}
