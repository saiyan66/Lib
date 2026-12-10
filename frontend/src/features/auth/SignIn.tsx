import { useEffect, useRef, useState, type FormEvent } from 'react';
import { AuthError, signIn, type AuthSession } from './api';
import { CreateAccount } from './CreateAccount';
import { GoogleSignIn } from './GoogleSignIn';

type Props = {
  onSignedIn: (session: AuthSession) => void;
  focusOnMount: boolean;
  sessionExpired: boolean;
};

export function SignIn({ onSignedIn, focusOnMount, sessionExpired }: Props) {
  const [pending, setPending] = useState(false);
  const [error, setError] = useState<AuthError | null>(null);
  const [creatingAccount, setCreatingAccount] = useState(false);
  const [accountCreated, setAccountCreated] = useState(false);
  const [email, setEmail] = useState('');
  const emailInput = useRef<HTMLInputElement>(null);
  const restoreEmailFocus = useRef(focusOnMount);

  useEffect(() => {
    if (!creatingAccount && restoreEmailFocus.current) {
      emailInput.current?.focus();
      restoreEmailFocus.current = false;
    }
  }, [creatingAccount]);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);

    setPending(true);
    setError(null);
    setAccountCreated(false);
    try {
      onSignedIn(await signIn(String(form.get('email')), String(form.get('password'))));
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
      <h2 id="sign-in-heading">Sign in</h2>
      {sessionExpired && !error && !accountCreated && <p role="status">Your session expired. Sign in again.</p>}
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
      {!pending && <GoogleSignIn onSignedIn={onSignedIn} />}
      {!showCreateAccountInAlert && (
        <p>
          <button type="button" className="auth-switch" disabled={pending} onClick={openRegistration}>
            Create account
          </button>
        </p>
      )}
    </section>
  );
}
