import { useEffect, useRef, useState, type FormEvent, type Ref } from 'react';
import { SessionExpiredError } from '../auth/api';
import type { CatalogueDocument } from '../catalogue/api';
import { DocumentRequestError, publishDraft, uploadDraft, type UploadAttempt } from './api';
import './admin.css';

const MAX_PDF_BYTES = 10 * 1024 * 1024;

type Draft = { attempt: UploadAttempt; document: CatalogueDocument };

type Workflow =
  | { phase: 'editing'; error?: string }
  | { phase: 'uploading'; attempt: UploadAttempt }
  | { phase: 'retry-upload'; attempt: UploadAttempt; error: string }
  | ({ phase: 'draft'; error?: string; needsUpload?: boolean } & Draft)
  | ({ phase: 'publishing' } & Draft)
  | { phase: 'published'; document: CatalogueDocument };

type Props = {
  accessToken: string;
  active: boolean;
  headingRef: Ref<HTMLHeadingElement>;
  onSessionExpired: () => void;
  onOpenLibrary: () => void;
  onPublished: () => void;
};

const announcements = {
  editing: '',
  uploading: 'Upload in progress.',
  'retry-upload': '',
  draft: 'Draft saved.',
  publishing: 'Publication in progress.',
  published: 'The document is now published.',
} as const;

function uploadError(status: number) {
  if (status === 403) return 'This account does not have admin access.';
  if (status === 409) return 'This upload key is already in use. Start over to upload a new draft.';
  if (status === 413) return 'Choose a PDF that is 10 MiB or smaller.';
  if (status === 415 || status === 422) return 'Check the title and choose a readable, unencrypted PDF.';
  return 'Could not upload the PDF. Try the same upload again.';
}

export function ManageDocuments({ accessToken, active, headingRef, onSessionExpired, onOpenLibrary, onPublished }: Props) {
  const [workflow, setWorkflow] = useState<Workflow>({ phase: 'editing' });
  const request = useRef<AbortController | null>(null);
  const feedback = useRef<HTMLHeadingElement>(null);
  const titleInput = useRef<HTMLInputElement>(null);
  const returnToTitle = useRef(false);

  useEffect(() => () => request.current?.abort(), []);
  useEffect(() => {
    if (!active) return;
    if (workflow.phase !== 'editing') feedback.current?.focus();
    else if (returnToTitle.current) {
      titleInput.current?.focus();
      returnToTitle.current = false;
    }
  }, [active, workflow.phase]);

  async function upload(attempt: UploadAttempt) {
    if (request.current) return;
    const controller = new AbortController();
    request.current = controller;
    setWorkflow({ phase: 'uploading', attempt });

    try {
      const document = await uploadDraft(attempt, accessToken, controller.signal);
      if (controller.signal.aborted) return;
      setWorkflow(document.is_published ? { phase: 'published', document } : { phase: 'draft', document, attempt });
      if (document.is_published) onPublished();
    } catch (error) {
      if (controller.signal.aborted) return;
      if (error instanceof SessionExpiredError) onSessionExpired();
      else setWorkflow({ phase: 'retry-upload', attempt, error: uploadError(error instanceof DocumentRequestError ? error.status : 0) });
    } finally {
      request.current = null;
    }
  }

  async function publish(draft: Draft) {
    if (request.current) return;
    const controller = new AbortController();
    request.current = controller;
    setWorkflow({ ...draft, phase: 'publishing' });

    try {
      const document = await publishDraft(draft.document.id, accessToken, controller.signal);
      if (!controller.signal.aborted) {
        setWorkflow({ phase: 'published', document });
        onPublished();
      }
    } catch (error) {
      if (controller.signal.aborted) return;
      if (error instanceof SessionExpiredError) {
        onSessionExpired();
        return;
      }
      const status = error instanceof DocumentRequestError ? error.status : 0;
      let message = 'Could not publish the draft. Try again.';
      if (status === 403) message = 'This account does not have admin access.';
      if (status === 409) message = 'This draft needs its PDF restored before publishing. Retry the original upload.';
      setWorkflow({ ...draft, phase: 'draft', needsUpload: status === 409, error: message });
    } finally {
      request.current = null;
    }
  }

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    const title = String(form.get('title')).trim();
    const kind = form.get('kind');
    const file = form.get('file');

    if (!title || (kind !== 'note' && kind !== 'ebook')) {
      setWorkflow({ phase: 'editing', error: 'Enter a title and choose a document type.' });
    } else if (!(file instanceof File) || file.size === 0) {
      setWorkflow({ phase: 'editing', error: 'Choose a PDF file.' });
    } else if (file.size > MAX_PDF_BYTES) {
      setWorkflow({ phase: 'editing', error: 'Choose a PDF that is 10 MiB or smaller.' });
    } else if (file.type === 'application/pdf') {
      void upload({ title, kind, file, key: crypto.randomUUID() });
    } else if ((!file.type || file.type === 'application/octet-stream') && /\.pdf$/i.test(file.name)) {
      const pdf = new File([file], file.name, { type: 'application/pdf', lastModified: file.lastModified });
      void upload({ title, kind, file: pdf, key: crypto.randomUUID() });
    } else {
      setWorkflow({ phase: 'editing', error: 'Choose a PDF file.' });
    }
  }

  function startOver() {
    returnToTitle.current = true;
    setWorkflow({ phase: 'editing' });
  }

  return (
    <div className="admin-documents" hidden={!active}>
      <div className="reader-intro">
        <h1 ref={headingRef} tabIndex={-1}>Manage documents</h1>
        <p>Upload a PDF as a draft, then publish it to the library.</p>
      </div>
      <span className="admin-announcement" role="status">{announcements[workflow.phase]}</span>

      {workflow.phase === 'editing' && (
        <section className="admin-card" aria-labelledby="admin-upload-heading">
          <h2 id="admin-upload-heading">Upload a PDF</h2>
          {workflow.error && <p className="admin-error" role="alert">{workflow.error}</p>}
          <form className="admin-form" onSubmit={submit}>
            <label htmlFor="admin-title">Title</label>
            <input id="admin-title" name="title" ref={titleInput} maxLength={255} required />
            <label htmlFor="admin-kind">Document type</label>
            <select id="admin-kind" name="kind" defaultValue="note">
              <option value="note">Note</option>
              <option value="ebook">E-book</option>
            </select>
            <label htmlFor="admin-file">PDF file</label>
            <input id="admin-file" name="file" type="file" accept="application/pdf,.pdf" aria-describedby="admin-file-help" required />
            <p id="admin-file-help">Choose an unencrypted PDF up to 10 MiB.</p>
            <button type="submit">Upload draft</button>
          </form>
        </section>
      )}

      {(workflow.phase === 'uploading' || workflow.phase === 'retry-upload') && (
        <section className="admin-card" aria-labelledby="admin-upload-status">
          <h2 id="admin-upload-status" ref={feedback} tabIndex={-1}>{workflow.attempt.title}</h2>
          {workflow.phase === 'uploading' ? <p>Uploading PDF…</p> : (
            <>
              <p className="admin-error" role="alert">{workflow.error}</p>
              <div className="admin-actions">
                <button type="button" onClick={() => void upload(workflow.attempt)}>Retry upload</button>
                <button type="button" className="admin-secondary" onClick={startOver}>Start over</button>
              </div>
            </>
          )}
        </section>
      )}

      {(workflow.phase === 'draft' || workflow.phase === 'publishing' || workflow.phase === 'published') && (
        <section className="admin-card" aria-labelledby="admin-draft-heading">
          <h2 id="admin-draft-heading" ref={feedback} tabIndex={-1}>{workflow.document.title}</h2>
          {workflow.phase === 'published' && (
            <>
              <p>Published to the library.</p>
              <div className="admin-actions">
                <button type="button" onClick={onOpenLibrary}>Open library</button>
                <button type="button" className="admin-secondary" onClick={startOver}>Upload another PDF</button>
              </div>
            </>
          )}
          {workflow.phase === 'publishing' && <p>Publishing…</p>}
          {workflow.phase === 'draft' && (
            <>
              <p>Draft saved. Publish it when you’re ready for readers to see it.</p>
              {workflow.error && <p className="admin-error" role="alert">{workflow.error}</p>}
              {workflow.needsUpload
                ? <button type="button" onClick={() => void upload(workflow.attempt)}>Retry upload</button>
                : <button type="button" onClick={() => void publish(workflow)}>Publish</button>}
            </>
          )}
        </section>
      )}
    </div>
  );
}
