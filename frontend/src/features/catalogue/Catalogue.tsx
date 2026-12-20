import { useEffect, useRef, useState } from 'react';
import { SessionExpiredError } from '../auth/api';
import { loadCatalogue, type CatalogueDocument, type CataloguePage } from './api';
import { DocumentRow } from './DocumentRow';
import './catalogue.css';

type Props = {
  accessToken: string;
  onSessionExpired: () => void;
  onOpen: (item: CatalogueDocument) => void;
};

export function Catalogue({ accessToken, onSessionExpired, onOpen }: Props) {
  const [request, setRequest] = useState({ offset: 0 });
  const [page, setPage] = useState<CataloguePage | null>(null);
  const [loading, setLoading] = useState(true);
  const [failed, setFailed] = useState(false);
  const heading = useRef<HTMLHeadingElement>(null);
  const shelf = useRef<HTMLUListElement>(null);

  useEffect(() => {
    const controller = new AbortController();
    async function load() {
      try {
        const next = await loadCatalogue(accessToken, request.offset, controller.signal);
        if (controller.signal.aborted) return;
        setPage((current) => {
          if (request.offset === 0 || !current) return next;
          const items = new Map([...current.items, ...next.items].map((item) => [item.id, item]));
          return { ...next, items: [...items.values()] };
        });
      } catch (error) {
        if (controller.signal.aborted) return;
        if (error instanceof SessionExpiredError) onSessionExpired();
        else setFailed(true);
      } finally {
        if (!controller.signal.aborted) setLoading(false);
      }
    }

    void load();
    return () => controller.abort();
  }, [accessToken, onSessionExpired, request]);

  function requestPage(offset: number) {
    const lastDownload = offset > 0
      ? shelf.current?.querySelector<HTMLButtonElement>('li:last-child .catalogue-download:not(:disabled)')
      : null;
    (lastDownload ?? heading.current)?.focus({ preventScroll: true });
    setFailed(false);
    setLoading(true);
    setRequest({ offset });
  }

  const nextOffset = page?.next_offset ?? null;

  return (
    <section className="catalogue" aria-labelledby="catalogue-heading">
      <h2 id="catalogue-heading" ref={heading} tabIndex={-1}>On the shelves</h2>
      <span className="catalogue-announcement" role="status">
        {!loading && !failed && request.offset > 0 && page && `Showing ${page.items.length} titles.`}
      </span>
      {!!page?.items.length && (
        <ul className="catalogue-list" aria-busy={loading} ref={shelf}>
          {page.items.map((item) => (
            <DocumentRow key={item.id} item={item} accessToken={accessToken} onSessionExpired={onSessionExpired} onOpen={onOpen} />
          ))}
        </ul>
      )}
      {loading && <p className="catalogue-state" role="status">Loading the shelves…</p>}
      {failed && (
        <div className="catalogue-state">
          <p role="alert">Could not load the library.</p>
          <button type="button" className="catalogue-secondary" onClick={() => requestPage(request.offset)}>Try again</button>
        </div>
      )}
      {!loading && !failed && page?.items.length === 0 && (
        <div className="catalogue-state">
          <p>No published documents yet.</p>
          <button type="button" className="catalogue-secondary" onClick={() => requestPage(0)}>Check again</button>
        </div>
      )}
      {!loading && !failed && nextOffset !== null && (
        <button type="button" className="catalogue-secondary catalogue-more" onClick={() => requestPage(nextOffset)}>
          Load more
        </button>
      )}
    </section>
  );
}
