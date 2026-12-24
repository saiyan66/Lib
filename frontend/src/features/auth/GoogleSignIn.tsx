import { useEffect, useRef, useState } from 'react';
import { AuthError, getGoogleChallenge, signInWithGoogle, type AuthSession } from './api';
import { loadGoogleIdentity } from './googleIdentity';

export function GoogleSignIn({ onSignedIn }: { onSignedIn: (session: AuthSession) => void }) {
  const button = useRef<HTMLDivElement>(null);
  const [error, setError] = useState<string | null>(null);
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    const element = button.current;
    if (!element) return;

    const controller = new AbortController();
    let expiryTimer: number | undefined;
    let exchanging = false;

    async function exchange(credential: string) {
      if (exchanging || controller.signal.aborted) return;
      exchanging = true;
      setError(null);
      try {
        const session = await signInWithGoogle(credential, controller.signal);
        if (!controller.signal.aborted) onSignedIn(session);
      } catch (error) {
        if (controller.signal.aborted) return;
        setError(error instanceof AuthError ? error.message : 'Google sign-in is unavailable. Try again.');
        setAttempt((value) => value + 1);
      }
    }

    async function prepare(element: HTMLDivElement) {
      const challenge = await getGoogleChallenge(controller.signal);
      if (!challenge) return;
      const expiresAt = Date.now() + challenge.expires_in * 1000;
      const google = await loadGoogleIdentity();
      if (controller.signal.aborted) return;
      google.initialize({
        client_id: challenge.client_id,
        nonce: challenge.nonce,
        ux_mode: 'popup',
        callback: ({ credential }) => { void exchange(credential); },
      });
      google.renderButton(element, { theme: 'outline', size: 'large', text: 'continue_with' });
      expiryTimer = window.setTimeout(() => {
        if (!exchanging) setAttempt((value) => value + 1);
      }, Math.max(0, expiresAt - Date.now()));
    }

    void prepare(element).catch(() => {
      if (!controller.signal.aborted) setError('Google sign-in is unavailable. Refresh to try again.');
    });
    return () => {
      controller.abort();
      window.clearTimeout(expiryTimer);
      element.replaceChildren();
    };
  }, [attempt, onSignedIn]);

  return (
    <>
      {error && <p className="sign-in-error" role="alert">{error}</p>}
      <div className="google-sign-in-button" ref={button} />
    </>
  );
}
