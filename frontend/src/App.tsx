import { useCallback, useEffect, useState } from 'react';
import type { AuthSession } from './features/auth/api';
import { SignIn } from './features/auth/SignIn';
import { ReaderWorkspace } from './features/reader/ReaderWorkspace';

export function App() {
  const [session, setSession] = useState<AuthSession | null>(null);
  const [signedOut, setSignedOut] = useState<'manual' | 'expired' | null>(null);

  const onSignedIn = useCallback((nextSession: AuthSession) => {
    setSignedOut(null);
    setSession(nextSession);
  }, []);

  const expireSession = useCallback(() => {
    setSession(null);
    setSignedOut('expired');
  }, []);

  useEffect(() => {
    if (!session) return;
    const timer = window.setTimeout(expireSession, Math.max(0, session.expiresAt - Date.now()));
    return () => window.clearTimeout(timer);
  }, [session, expireSession]);

  if (session) {
    return (
      <ReaderWorkspace
        session={session}
        onSessionExpired={expireSession}
        onSignOut={() => {
          setSession(null);
          setSignedOut('manual');
        }}
      />
    );
  }

  return (
    <main className="shell">
      <SignIn
        onSignedIn={onSignedIn}
        focusOnMount={signedOut !== null}
        sessionExpired={signedOut === 'expired'}
      />
    </main>
  );
}
