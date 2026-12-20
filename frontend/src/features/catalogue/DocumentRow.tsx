import { useEffect, useRef, useState } from 'react';
import { SessionExpiredError } from '../auth/api';
import { downloadPdf, type CatalogueDocument } from './api';

type Props = {
  item: CatalogueDocument;
  accessToken: string;
  onSessionExpired: () => void;
  onOpen: (item: CatalogueDocument) => void;
};

function savePdf(pdf: Blob, title: string) {
  const fileName = title.trim().replace(/[<>:"/\\|?*\u0000-\u001f]/g, '-').slice(0, 120).trim();
  const url = URL.createObjectURL(pdf);
  const link = document.createElement('a');
  link.href = url;
  link.download = `${fileName || 'document'}.pdf`;
  document.body.append(link);
  try {
    link.click();
  } finally {
    link.remove();
    window.setTimeout(() => URL.revokeObjectURL(url), 1000);
  }
}

export function DocumentRow({ item, accessToken, onSessionExpired, onOpen }: Props) {
  const [downloading, setDownloading] = useState(false);
  const [failed, setFailed] = useState(false);
  const request = useRef<AbortController | null>(null);

  useEffect(() => () => request.current?.abort(), []);

  async function download() {
    if (request.current) return;
    const controller = new AbortController();
    request.current = controller;
    setDownloading(true);
    setFailed(false);

    try {
      const pdf = await downloadPdf(item.id, accessToken, controller.signal);
      if (!controller.signal.aborted) savePdf(pdf, item.title);
    } catch (error) {
      if (controller.signal.aborted) return;
      if (error instanceof SessionExpiredError) onSessionExpired();
      else setFailed(true);
    } finally {
      request.current = null;
      if (!controller.signal.aborted) setDownloading(false);
    }
  }

  return (
    <li className="catalogue-document" data-kind={item.kind}>
      <span className="catalogue-spine" aria-hidden="true" />
      <div className="catalogue-document-label">
        <h3>{item.title}</h3>
        <p>{item.kind === 'ebook' ? 'E-book' : 'Note'}</p>
      </div>
      <div className="catalogue-document-actions">
        <button type="button" className="catalogue-open" aria-label={`Read: ${item.title}`} onClick={() => onOpen(item)}>
          Read
        </button>
        <button
          type="button"
          className="catalogue-download"
          aria-label={`${downloading ? 'Downloading' : 'Download PDF'}: ${item.title}`}
          disabled={downloading}
          onClick={() => void download()}
        >
          <span aria-hidden="true">↓</span> {downloading ? 'Downloading…' : 'Download PDF'}
        </button>
      </div>
      {failed && <p className="catalogue-download-error" role="alert">Could not download this PDF. Try again.</p>}
    </li>
  );
}
