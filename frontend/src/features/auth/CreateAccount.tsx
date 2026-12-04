import { useEffect, useRef, useState, type FormEvent } from 'react';
import { AuthError, register } from './api';

type Props = {
  initialEmail: string;
  onBack: (email: string) => void;
  onCreated: (email: string) => void;
};

export function CreateAccount({ initialEmail, onBack, onCreated }: Props) {
  const [pending, setPending] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const heading = useRef<HTMLHeadingElement>(null);
  const emailInput = useRef<HTMLInputElement>(null);

  useEffect(() => heading.current?.focus(), []);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    const password = String(form.get('password'));

    if (password !== form.get('confirmPassword')) {
      setError('Passwords do not match.');
      return;
    }

    setPending(true);
    setError(null);
    try {
      const account = await register(String(form.get('email')), password);
      onCreated(account.email);
    } catch (error) {
      setError(error instanceof AuthError ? error.message : 'Account creation is unavailable. Try again.');
    } finally {
      setPending(false);
    }
  }

  return (
    <section className="sign-in-card" aria-labelledby="create-account-heading">
      <h2 id="create-account-heading" ref={heading} tabIndex={-1}>Create account</h2>
      {error && <p className="sign-in-error" role="alert">{error}</p>}
      <form className="sign-in-form" aria-busy={pending} onSubmit={submit}>
        <label htmlFor="register-email">Email</label>
        <input
          id="register-email"
          ref={emailInput}
          name="email"
          inputMode="email"
          autoComplete="username"
          defaultValue={initialEmail}
          required
          disabled={pending}
        />
        <label htmlFor="register-password">Password</label>
        <input id="register-password" name="password" type="password" autoComplete="new-password" required disabled={pending} />
        <label htmlFor="confirm-password">Confirm password</label>
        <input id="confirm-password" name="confirmPassword" type="password" autoComplete="new-password" required disabled={pending} />
        <button type="submit" disabled={pending}>{pending ? 'Creating account…' : 'Create account'}</button>
      </form>
      <p>
        <button type="button" className="auth-switch" disabled={pending} onClick={() => onBack(emailInput.current?.value ?? initialEmail)}>
          Back to sign in
        </button>
      </p>
    </section>
  );
}
