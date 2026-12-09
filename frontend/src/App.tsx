import { useEffect, useState } from 'react';
import { SignIn } from './features/auth/SignIn';

const statusMessages = {
  checking: 'Checking the API and database…',
  ready: 'The API and database are ready.',
  unavailable: 'The API or database is unavailable.',
};

type ServiceStatus = keyof typeof statusMessages;

export function App() {
  const [status, setStatus] = useState<ServiceStatus>('checking');
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    const controller = new AbortController();
    const timeout = window.setTimeout(() => controller.abort(), 8000);
    let active = true;

    async function checkReadiness() {
      try {
        const response = await fetch('/api/ready', {
          signal: controller.signal,
          cache: 'no-store',
        });
        if (active) setStatus(response.ok ? 'ready' : 'unavailable');
      } catch {
        if (active) setStatus('unavailable');
      } finally {
        window.clearTimeout(timeout);
      }
    }

    void checkReadiness();
    return () => {
      active = false;
      window.clearTimeout(timeout);
      controller.abort();
    };
  }, [attempt]);

  function retry() {
    setStatus('checking');
    setAttempt((previous) => previous + 1);
  }

  return (
    <main className="shell">
      {/* <header className="heading">
        <h1>Libby</h1>
        <a href="/api/docs">API documentation</a>
      </header> */}
      <SignIn />
      {/* <section className="status-card" aria-labelledby="service-status">
        <h2 id="service-status">Service status</h2>
        <p className="status" data-status={status} role="status">
          {statusMessages[status]}
        </p>
        <button type="button" disabled={status === 'checking'} onClick={retry}>
          Check again
        </button>
      </section> */}
    </main>
  );
}
