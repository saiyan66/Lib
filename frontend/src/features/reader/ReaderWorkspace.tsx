import { useEffect, useRef, useState } from 'react';
import { ManageDocuments } from '../admin/ManageDocuments';
import type { AuthSession } from '../auth/api';
import type { CatalogueDocument } from '../catalogue/api';
import { Catalogue } from '../catalogue/Catalogue';
import { PdfReader } from './PdfReader';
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
  const adminHeading = useRef<HTMLHeadingElement>(null);
  const [view, setView] = useState<'library' | 'manage'>('library');
  const [openDocument, setOpenDocument] = useState<CatalogueDocument | null>(null);
  const [savingPage, setSavingPage] = useState(false);
  const [catalogueRevision, setCatalogueRevision] = useState(0);
  const [greeting, setGreeting] = useState(greetingForLocalTime);
  const isAdmin = session.account.role === 'admin';
  const managing = isAdmin && view === 'manage';

  useEffect(() => {
    if (managing) adminHeading.current?.focus();
    else if (!openDocument) heading.current?.focus();
  }, [managing, openDocument]);
  useEffect(() => {
    const timer = window.setInterval(() => setGreeting(greetingForLocalTime()), 60_000);
    return () => window.clearInterval(timer);
  }, []);
  const email = session.account.email;

  function openLibrary() {
    setView('library');
    setOpenDocument(null);
  }

  return (
    <div className="reader-workspace">
      <aside className="reader-rail" aria-label="Reader workspace">
        <div className="reader-brand">Libby<span aria-hidden="true">.</span></div>
        <nav className="reader-spaces" aria-label="Workspaces">
          <p>Workspaces</p>
          <button type="button" disabled={savingPage} aria-current={!managing ? 'page' : undefined} onClick={openLibrary}>Reading room</button>
        </nav>
        <div className="reader-account">
          <span className="reader-avatar" aria-hidden="true">{email.slice(0, 1).toUpperCase()}</span>
          <span className="reader-account-email">{email}</span>
        </div>
      </aside>

      <div className="reader-body">
        <header className="reader-header" data-admin={isAdmin}>
          <nav className="reader-tabs" aria-label="Library navigation">
            <button type="button" disabled={savingPage} aria-current={!managing ? 'page' : undefined} onClick={openLibrary}>Library</button>
            {isAdmin && (
              <button type="button" disabled={savingPage} aria-current={managing ? 'page' : undefined} onClick={() => setView('manage')}>Manage documents</button>
            )}
            <span className="reader-planned">Study sessions <small>Planned</small></span>
          </nav>
          <button type="button" className="reader-sign-out" onClick={onSignOut}>Sign out</button>
        </header>

        <main className="reader-main">
          {!managing && (
            <div hidden={openDocument !== null}>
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
              <Catalogue key={catalogueRevision} accessToken={session.accessToken} onSessionExpired={onSessionExpired} onOpen={setOpenDocument} />
            </div>
          )}
          {!managing && openDocument && (
            <PdfReader
              key={openDocument.id}
              item={openDocument}
              accessToken={session.accessToken}
              onBack={openLibrary}
              onSessionExpired={onSessionExpired}
              onSavingChange={setSavingPage}
            />
          )}
          {isAdmin && (
            <ManageDocuments
              accessToken={session.accessToken}
              active={managing}
              headingRef={adminHeading}
              onSessionExpired={onSessionExpired}
              onOpenLibrary={openLibrary}
              onPublished={() => setCatalogueRevision((revision) => revision + 1)}
            />
          )}
        </main>
      </div>
    </div>
  );
}
