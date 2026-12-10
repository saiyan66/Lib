import { withDeadline } from '../../shared/withDeadline';

export type CatalogueDocument = {
  id: string;
  title: string;
  kind: 'note' | 'ebook';
};

export type CataloguePage = {
  items: CatalogueDocument[];
  next_offset: number | null;
};

export class SessionExpiredError extends Error {}

async function catalogueRequest(path: string, accessToken: string, signal: AbortSignal) {
  const response = await fetch(path, {
    headers: { Authorization: `Bearer ${accessToken}` },
    cache: 'no-store',
    signal,
  });

  if (response.status === 401) throw new SessionExpiredError();
  if (!response.ok) throw new Error('Catalogue request failed');
  return response;
}

export function loadCatalogue(accessToken: string, offset: number, abort: AbortSignal): Promise<CataloguePage> {
  return withDeadline(abort, 10_000, async (signal) => {
    const response = await catalogueRequest(`/api/v1/documents?offset=${offset}`, accessToken, signal);
    return response.json();
  });
}

export function downloadPdf(id: string, accessToken: string, abort: AbortSignal): Promise<Blob> {
  return withDeadline(abort, 30_000, async (signal) => {
    const response = await catalogueRequest(`/api/v1/documents/${encodeURIComponent(id)}/download`, accessToken, signal);
    if (response.headers.get('Content-Type')?.split(';')[0].trim().toLowerCase() !== 'application/pdf') {
      throw new Error('Expected a PDF response');
    }
    return response.blob();
  });
}
