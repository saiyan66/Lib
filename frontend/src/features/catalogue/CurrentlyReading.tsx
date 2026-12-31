import { useEffect, useRef, useState } from 'react';
import { SessionExpiredError } from '../auth/api';
import { loadCurrentlyReading, type CatalogueDocument, type ReadingItem } from './api';
import './catalogue.css';

type Props = {
  accessToken: string;
  onSessionExpired: () => void;
  onOpen: (item: CatalogueDocument) => void;
  onViewAll?: () => void;
};

export function CurrentlyReading({ accessToken, onSessionExpired, onOpen, onViewAll }: Props) {
  const limit = onViewAll ? 3 : 20;
  const [items, setItems] = useState<ReadingItem[]>([]);
  const [nextOffset, setNextOffset] = useState<number | null>(null);
  const [loading, setLoading] = useState(true);
  const [failed, setFailed] = useState(false);
  const [request, setRequest] = useState({ offset: 0 });
  const list = useRef<HTMLUListElement>(null);

  useEffect(() => {
    const controller = new AbortController();
    async function load() {
      try {
        const page = await loadCurrentlyReading(accessToken, limit, request.offset, controller.signal);
        if (controller.signal.aborted) return;
        setItems((previous) => {
          if (!request.offset) return page.items;
          const byId = new Map([...previous, ...page.items].map((item) => [item.id, item]));
          return [...byId.values()];
        });
        setNextOffset(page.next_offset);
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
  }, [accessToken, onSessionExpired, request, limit]);

  function requestPage(offset: number) {
    if (offset) list.current?.querySelector<HTMLButtonElement>('li:last-child button')?.focus({ preventScroll: true });
    setLoading(true);
    setFailed(false);
    setRequest({ offset });
  }

  if (onViewAll && !items.length && !failed) return null;

  return (
    <section className="catalogue currently-reading" aria-labelledby="currently-reading-heading">
      <div className="reading-heading">
        <h2 id="currently-reading-heading">Currently Reading</h2>
        {onViewAll && nextOffset !== null && (
          <button type="button" className="catalogue-secondary" onClick={onViewAll}>View all</button>
        )}
      </div>
      {items.length > 0 && (
        <ul className="reading-list" aria-busy={loading} ref={list}>
          {items.map((item) => (
            <li key={item.id}>
              <div className="reading-details">
                <h3>{item.title}</h3>
                <div className="reading-position">
                  <span>Page {item.page} of {item.page_count}</span>
                  <progress
                    aria-label={`Reading progress for ${item.title}`}
                    aria-valuetext={`Page ${item.page} of ${item.page_count}, ${item.percentage}%`}
                    value={item.page}
                    max={item.page_count}
                  />
                  <span>{item.percentage}%</span>
                </div>
              </div>
              <button type="button" className="catalogue-open" aria-label={`Resume: ${item.title}`} onClick={() => onOpen(item)}>
                Resume
              </button>
            </li>
          ))}
        </ul>
      )}
      {loading && <p className="catalogue-state" role="status">Loading your reading list…</p>}
      {failed && (
        <div className="catalogue-state">
          <p role="alert">Could not load your reading progress.</p>
          <button type="button" className="catalogue-secondary" onClick={() => requestPage(request.offset)}>Try again</button>
        </div>
      )}
      {!loading && !failed && !items.length && (
        <p className="catalogue-state">Open a PDF in the library to start your reading list.</p>
      )}
      {!onViewAll && !failed && !loading && nextOffset !== null && (
        <button type="button" className="catalogue-secondary catalogue-more" onClick={() => requestPage(nextOffset)}>
          Load more
        </button>
      )}
    </section>
  );
}
