import { useEffect, useRef, useState } from 'react';
import type { AuthSession } from '../auth/api';
import { Catalogue } from '../catalogue/Catalogue';
import './reader.css';

type Props = {
  session: AuthSession;
  onSessionExpired: () => void;
  onSignOut: () => void;
};

function greetingForLocalTime() {
  const hour = new Date().getHours();
  if (hour < 12) return 'Good morning.';
  if (hour < 18) return 'Good afternoon.';
  return 'Good evening.';
}

export function ReaderWorkspace({ session, onSessionExpired, onSignOut }: Props) {
  const heading = useRef<HTMLHeadingElement>(null);
  const [greeting, setGreeting] = useState(greetingForLocalTime);
  useEffect(() => heading.current?.focus(), []);
  useEffect(() => {
    const timer = window.setInterval(() => setGreeting(greetingForLocalTime()), 60_000);
    return () => window.clearInterval(timer);
  }, []);
  const email = session.account.email;

  return (
    <div className="reader-workspace">
      <aside className="reader-rail" aria-label="Reader workspace">
        <div className="reader-brand">Libby<span aria-hidden="true">.</span></div>
        <nav className="reader-spaces" aria-label="Workspaces">
          <p>Workspaces</p>
          <a href="#reader-library" aria-current="page">Reading room</a>
        </nav>
        <div className="reader-account">
          <span className="reader-avatar" aria-hidden="true">{email.slice(0, 1).toUpperCase()}</span>
          <span className="reader-account-email">{email}</span>
        </div>
      </aside>

      <div className="reader-body">
        <header className="reader-header">
          <nav className="reader-tabs" aria-label="Reading features">
            <a href="#reader-library" aria-current="page">Library</a>
            <span className="reader-planned">Study sessions <small>Planned</small></span>
          </nav>
          <button type="button" className="reader-sign-out" onClick={onSignOut}>Sign out</button>
        </header>

        <main className="reader-main">
          <div className="reader-intro">
            <h1 id="reader-library" ref={heading} tabIndex={-1}>{greeting}</h1>
            <p>Browse published notes and e-books.</p>
          </div>
          <section className="reader-session" aria-labelledby="session-preview-heading">
            <div>
              <h2 id="session-preview-heading">Study session preview</h2>
              <time dateTime="PT25M">25:00</time>
            </div>
            <button type="button" disabled>Join session</button>
          </section>
          <Catalogue accessToken={session.accessToken} onSessionExpired={onSessionExpired} />
        </main>
      </div>
    </div>
  );
}
