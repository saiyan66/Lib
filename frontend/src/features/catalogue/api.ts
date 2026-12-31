import { withDeadline } from '../../shared/withDeadline';
import { SessionExpiredError } from '../auth/api';

export type CatalogueDocument = {
  id: string;
  title: string;
  kind: 'note' | 'ebook';
};

export type CataloguePage = {
  items: CatalogueDocument[];
  next_offset: number | null;
};

export type ReadingItem = CatalogueDocument & {
  page: number;
  page_count: number;
  percentage: number;
};

type ReadingPage = {
  items: ReadingItem[];
  next_offset: number | null;
};

export class ReadingVersionChangedError extends Error {}

async function catalogueRequest(path: string, accessToken: string, signal: AbortSignal, options: RequestInit = {}) {
  const headers = new Headers(options.headers);
  headers.set('Authorization', `Bearer ${accessToken}`);
  const response = await fetch(path, {
    ...options,
    headers,
    cache: 'no-store',
    signal,
  });

  if (response.status === 401) throw new SessionExpiredError();
  if (response.status === 409) throw new ReadingVersionChangedError();
  if (!response.ok) throw new Error('Catalogue request failed');
  return response;
}

export function loadCatalogue(accessToken: string, offset: number, abort: AbortSignal): Promise<CataloguePage> {
  return withDeadline(abort, 10_000, async (signal) => {
    const response = await catalogueRequest(`/api/v1/documents?offset=${offset}`, accessToken, signal);
    return response.json();
  });
}

export function loadCurrentlyReading(accessToken: string, limit: number, offset: number, abort: AbortSignal): Promise<ReadingPage> {
  return withDeadline(abort, 10_000, async (signal) => {
    const response = await catalogueRequest(
      `/api/v1/documents/currently-reading?limit=${limit}&offset=${offset}`, accessToken, signal,
    );
    return response.json();
  });
}

export function downloadPdf(id: string, accessToken: string, abort: AbortSignal): Promise<Blob> {
  return withDeadline(abort, 30_000, async (signal) => {
    const response = await requestPdf(id, accessToken, signal);
    return response.blob();
  });
}

async function requestPdf(id: string, accessToken: string, signal: AbortSignal, includeProgress = false) {
  const path = `/api/v1/documents/${encodeURIComponent(id)}/download`;
  const response = await catalogueRequest(includeProgress ? `${path}?include_progress=true` : path, accessToken, signal);
  if (response.headers.get('Content-Type')?.split(';')[0].trim().toLowerCase() !== 'application/pdf') {
    throw new Error('Expected a PDF response');
  }
  return response;
}

export function loadReadingPdf(id: string, accessToken: string, abort: AbortSignal) {
  return withDeadline(abort, 30_000, async (signal) => {
    const response = await requestPdf(id, accessToken, signal, true);
    const version = response.headers.get('X-Document-Version');
    const page = Number(response.headers.get('X-Reading-Page'));
    const pageCount = Number(response.headers.get('X-Page-Count'));
    if (!version || !Number.isSafeInteger(page) || page < 1 || !Number.isSafeInteger(pageCount) || pageCount < 1) {
      throw new Error('PDF reading metadata is missing');
    }
    return { data: new Uint8Array(await response.arrayBuffer()), version, page, pageCount };
  });
}

export function saveReadingProgress(id: string, version: string, position: number | 'open', accessToken: string, abort: AbortSignal) {
  const progress = position === 'open' ? { action: 'open' } : { page: position };
  return withDeadline(abort, 10_000, async (signal) => {
    await catalogueRequest(`/api/v1/documents/${encodeURIComponent(id)}/progress`, accessToken, signal, {
      method: 'PUT',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ version_id: version, ...progress }),
    });
  });
}
