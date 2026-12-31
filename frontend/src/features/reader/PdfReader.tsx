import { useCallback, useEffect, useRef, useState } from 'react';
import type { PDFDocumentLoadingTask, PDFDocumentProxy, RenderTask } from 'pdfjs-dist';
import workerUrl from 'pdfjs-dist/legacy/build/pdf.worker.min.mjs?url';
import { SessionExpiredError } from '../auth/api';
import { loadReadingPdf, ReadingVersionChangedError, saveReadingProgress, type CatalogueDocument } from '../catalogue/api';
import { DocumentQuestions } from '../document-qa/DocumentQuestions';
import './pdf-reader.css';

type Props = {
  item: CatalogueDocument;
  accessToken: string;
  backLabel: string;
  onBack: () => void;
  onSessionExpired: () => void;
  onSavingChange: (saving: boolean) => void;
};

type LoadedPdf = { pdf: PDFDocumentProxy; version: string };

function PdfPage({ pdf, page }: { pdf: PDFDocumentProxy; page: number }) {
  const frame = useRef<HTMLDivElement>(null);
  const canvas = useRef<HTMLCanvasElement>(null);
  const [width, setWidth] = useState(0);
  const [rendered, setRendered] = useState(false);
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    const element = frame.current;
    if (!element) return;
    const observer = new ResizeObserver(([entry]) => setWidth(Math.floor(entry.contentRect.width)));
    observer.observe(element);
    return () => observer.disconnect();
  }, []);

  useEffect(() => {
    const element = canvas.current;
    if (!element || width <= 0) return;
    let active = true;
    let task: RenderTask | undefined;
    setRendered(false);
    setFailed(false);

    async function render(canvas: HTMLCanvasElement) {
      try {
        const source = await pdf.getPage(page);
        if (!active) return;
        const original = source.getViewport({ scale: 1 });
        const pixelRatio = Math.min(window.devicePixelRatio || 1, 2);
        const scale = Math.min(width / original.width, 1.5, 4096 / (Math.max(original.width, original.height) * pixelRatio));
        const viewport = source.getViewport({ scale });
        canvas.width = Math.ceil(viewport.width * pixelRatio);
        canvas.height = Math.ceil(viewport.height * pixelRatio);
        canvas.style.width = `${viewport.width}px`;
        task = source.render({ canvas, viewport, transform: [pixelRatio, 0, 0, pixelRatio, 0, 0] });
        await task.promise;
        if (active) setRendered(true);
      } catch {
        if (active) setFailed(true);
      }
    }

    void render(element);
    return () => {
      active = false;
      task?.cancel();
    };
  }, [pdf, page, width]);

  return (
    <div className="pdf-page" ref={frame}>
      {!rendered && <p role={failed ? 'alert' : 'status'}>{failed ? 'Could not display this page.' : 'Loading page…'}</p>}
      <canvas hidden={!rendered} ref={canvas} role="img" aria-label={`PDF page ${page}`} />
    </div>
  );
}

export function PdfReader({ item, accessToken, backLabel, onBack, onSessionExpired, onSavingChange }: Props) {
  const heading = useRef<HTMLHeadingElement>(null);
  const pageControls = useRef<HTMLDivElement>(null);
  const saveRequest = useRef<AbortController | null>(null);
  const [pdf, setPdf] = useState<LoadedPdf | null>(null);
  const [page, setPage] = useState(1);
  const [failed, setFailed] = useState(false);
  const [attempt, setAttempt] = useState(0);
  const [saveStatus, setSaveStatus] = useState<'idle' | 'saving' | 'saved' | 'failed' | 'open-failed'>('idle');
  const [versionChanged, setVersionChanged] = useState(false);

  useEffect(() => heading.current?.focus(), []);
  useEffect(() => () => {
    if (saveRequest.current) {
      saveRequest.current.abort();
      onSavingChange(false);
    }
  }, [onSavingChange]);

  const savePosition = useCallback(async (version: string, position: number | 'open') => {
    if (saveRequest.current) return;
    const controller = new AbortController();
    saveRequest.current = controller;
    setSaveStatus('saving');
    onSavingChange(true);
    try {
      await saveReadingProgress(item.id, version, position, accessToken, controller.signal);
      if (!controller.signal.aborted) setSaveStatus(position === 'open' ? 'idle' : 'saved');
    } catch (error) {
      if (controller.signal.aborted) return;
      if (error instanceof SessionExpiredError) onSessionExpired();
      else if (error instanceof ReadingVersionChangedError) {
        setVersionChanged(true);
        setSaveStatus('idle');
      } else setSaveStatus(position === 'open' ? 'open-failed' : 'failed');
    } finally {
      saveRequest.current = null;
      if (!controller.signal.aborted) onSavingChange(false);
    }
  }, [item.id, accessToken, onSessionExpired, onSavingChange]);

  useEffect(() => {
    const controller = new AbortController();
    let task: PDFDocumentLoadingTask | undefined;

    async function load() {
      try {
        const [file, pdfjs] = await Promise.all([
          loadReadingPdf(item.id, accessToken, controller.signal),
          import('pdfjs-dist/legacy/build/pdf.mjs'),
        ]);
        if (controller.signal.aborted) return;
        pdfjs.GlobalWorkerOptions.workerSrc = workerUrl;
        task = pdfjs.getDocument({
          data: file.data,
          cMapUrl: '/pdfjs/cmaps/',
          iccUrl: '/pdfjs/iccs/',
          standardFontDataUrl: '/pdfjs/standard_fonts/',
          wasmUrl: '/pdfjs/wasm/',
        });
        const document = await task.promise;
        if (controller.signal.aborted) return;
        if (document.numPages !== file.pageCount) throw new Error('PDF page count changed');
        setPage(Math.min(file.page, document.numPages));
        setPdf({ pdf: document, version: file.version });
        void savePosition(file.version, 'open');
      } catch (error) {
        if (controller.signal.aborted) return;
        if (error instanceof SessionExpiredError) onSessionExpired();
        else setFailed(true);
      }
    }

    void load();
    return () => {
      controller.abort();
      void task?.destroy().catch(() => {});
    };
  }, [item.id, accessToken, onSessionExpired, attempt, savePosition]);

  function reopen() {
    setPdf(null);
    setFailed(false);
    setSaveStatus('idle');
    setVersionChanged(false);
    setAttempt((previous) => previous + 1);
  }

  function turnTo(next: number) {
    if (!pdf || saveRequest.current || versionChanged || !Number.isInteger(next) || next < 1 || next > pdf.pdf.numPages) return;
    setPage(next);
    void savePosition(pdf.version, next);
  }

  function goToCitation(next: number) {
    if (next !== page) turnTo(next);
    window.requestAnimationFrame(() => {
      pageControls.current?.focus({ preventScroll: true });
      pageControls.current?.scrollIntoView({ block: 'start' });
    });
  }

  const saving = saveStatus === 'saving';

  return (
    <section className="pdf-reader" aria-labelledby="pdf-title">
      <button type="button" className="pdf-back" disabled={saving} onClick={onBack}>{backLabel}</button>
      <div className="reader-intro">
        <h1 id="pdf-title" ref={heading} tabIndex={-1}>{item.title}</h1>
      </div>

      {!pdf && (failed ? (
        <div className="catalogue-state">
          <p role="alert">Could not open this PDF.</p>
          <button type="button" className="catalogue-secondary" onClick={reopen}>Try again</button>
        </div>
      ) : <p role="status">Opening PDF…</p>)}

      {pdf && (
        <>
          <DocumentQuestions
            key={pdf.version}
            documentId={item.id}
            version={pdf.version}
            accessToken={accessToken}
            savingPage={saving}
            versionChanged={versionChanged}
            onCitePage={goToCitation}
            onVersionChanged={() => setVersionChanged(true)}
            onSessionExpired={onSessionExpired}
          />
          <div className="pdf-controls" ref={pageControls} tabIndex={-1} role="group" aria-label="Page controls">
            <button type="button" aria-disabled={saving || page === 1 || versionChanged} onClick={() => turnTo(page - 1)}>Previous page</button>
            <span aria-live="polite">Page {page} of {pdf.pdf.numPages}</span>
            <button type="button" aria-disabled={saving || page === pdf.pdf.numPages || versionChanged} onClick={() => turnTo(page + 1)}>Next page</button>
          </div>
          <div className="pdf-save-status" role="status">
            {versionChanged ? (
              <>This PDF has a new version. <button type="button" disabled={saving} onClick={reopen}>Open current version</button></>
            ) : (
              <>
                {saving && 'Saving page…'}
                {saveStatus === 'saved' && 'Page saved.'}
                {saveStatus === 'open-failed' && (
                  <>Could not record this reading session. <button type="button" onClick={() => void savePosition(pdf.version, 'open')}>Retry save</button></>
                )}
                {saveStatus === 'failed' && (
                  <>Could not save your page. <button type="button" onClick={() => turnTo(page)}>Retry save</button></>
                )}
              </>
            )}
          </div>
          <PdfPage key={page} pdf={pdf.pdf} page={page} />
        </>
      )}
    </section>
  );
}
