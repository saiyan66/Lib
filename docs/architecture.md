# Digital Library architecture

Keep React, FastAPI, and PostgreSQL. Start with one FastAPI application organized around accounts, the library catalogue, study sessions, and document Q&A. These areas can share database transactions and authorization rules while the product takes shape. Run the frontend, API, and database in separate containers. Add an ingestion worker when uploads require durable background processing.

## First protected endpoint — `GET /api/v1/auth/me`

Login issues a JWT. `/me` turns that token into a trusted account identity. The React login screen can use it to load the signed-in user, and catalogue and study-session routes can reuse the same authentication dependency. The route uses the existing `users` table.

- **Request.** Pass `Authorization: Bearer <access_token>`. The OpenAPI Bearer scheme adds Swagger's **Authorize** dialog, which accepts the token from the JSON login response.
- **Success.** Return `200` with `id` and `email` for the current user. Set `Cache-Control: no-store` on the account response.
- **Authentication.** Use one token module for signing and validation. Allow only `HS256`, validate the signature, issuer, audience, and timestamps, and look up the UUID in `sub` in PostgreSQL. Checking the account on each protected request makes deactivation effective even when an issued token has time left. [JWT best current practices](https://www.rfc-editor.org/rfc/rfc8725#section-3)
- **Failures.** Use `401` with `WWW-Authenticate: Bearer` for missing or invalid tokens and for accounts that are inactive or gone. Use `503` when PostgreSQL is unavailable. Later protected endpoints can use `403` for a signed-in account that lacks permission.

```mermaid
sequenceDiagram
    participant Client as Swagger or React login
    participant API as FastAPI through Nginx
    participant DB as PostgreSQL
    Client->>API: POST /api/v1/auth/login with email and password
    API->>DB: Find user by email
    DB-->>API: User UUID, password hash, and active status
    Note over API: Verify password and sign JWT with sub set to the UUID
    API-->>Client: 200 with access_token and expires_in 900
    Client->>API: GET /api/v1/auth/me with Bearer token
    Note over API: Verify JWT and read the subject UUID
    API->>DB: Find user by UUID and check active status
    DB-->>API: Current account record
    API-->>Client: 200 with id and email
```

## Stack decision

- **FastAPI** fits a React app that will also serve mobile clients. It produces an OpenAPI contract and keeps document ingestion and Q&A close to the Python tooling that will handle them.
- **Django** is worth choosing if built-in staff administration and user management are the main way to ship the first release faster. Its admin can give staff a working catalogue interface early while React serves readers. 
- **NestJS** is a good fit if the team wants TypeScript across the frontend and backend and prefers Nest's module conventions. Factor in how the team would run document extraction and indexing.
- **Firebase** has a no-cost Spark plan for some products. Cloud Storage for Firebase requires a Blaze billing account, with no-cost usage where eligible. Firebase SQL Connect uses managed PostgreSQL with separate Cloud SQL billing. Self-hosted PostgreSQL under Compose is a closer fit for the local development setup. [Firebase pricing plans](https://firebase.google.com/docs/projects/billing/firebase-pricing-plans) · [Cloud Storage billing](https://firebase.google.com/docs/storage/faqs-storage-changes-announced-sept-2024) · [SQL Connect pricing](https://firebase.google.com/docs/sql-connect/pricing)

## Running today

```mermaid
flowchart LR
    Browser -->|localhost 8080| Web["Nginx and React"]
    Web -->|"/api/*"| API["FastAPI"]
    API -->|"Account lookups and readiness query"| DB[(PostgreSQL)]
    Migrate["One-off Alembic job"] -->|"Apply schema revisions at startup"| DB
    DB --- Volume[(Docker volume)]
```

Nginx serves the frontend and proxies `/api/` on the same origin. FastAPI and PostgreSQL communicate on the Compose network. The host publishes only the web port, bound to loopback for local development. A one-off migration container applies Alembic revisions before the API starts.

## Folder structure

Group code by feature so the routes, validation, and database models for one feature are easy to find together. Add a folder when its first slice needs it. The `planned` paths below show where later code will live.

```text
backend/
  app/
    main.py                 # App setup, router registration, health endpoints
    database.py             # Shared SQLAlchemy engine and model base
    auth/
      routes.py             # Registration, password login, and current account
      google.py             # Google token verification and Libby token exchange
      accounts.py           # Account creation shared by the API and CLI
      models.py             # SQLAlchemy User model
      credentials.py        # Email validation and password hashing
      create_user.py        # Terminal account creation
      tokens.py             # JWT issuance and validation
      dependencies.py       # Load the authenticated account
    catalog/                # Document metadata and the published catalogue
    study/                  # Study rooms and membership
    document_qa/            # Planned — ingestion, retrieval, and questions
  alembic/
    versions/               # Ordered migrations for all backend features
frontend/
  src/
    main.tsx                # React entry point
    App.tsx                 # Top-level component and screen composition
    features/
      auth/                 # Registration and sign-in screens and API calls
docs/
  architecture.md          # Architecture decisions and delivery order
compose.yaml               # Container images, networking, and startup dependencies
```

Keep HTTP inputs and outputs in routes or `schemas.py`, database columns and constraints in `models.py`, and multi-step operations in `service.py` when a feature needs them. A simple query can stay close to its endpoint. Register feature routers in `main.py`. When a feature adds a table, include its model in Alembic's `env.py` and commit the model and schema revision together. Use `/api/v1` for product endpoints so React and a future mobile client can share the contract.

## Delivery phases

Treat each numbered item within a phase as a separate slice. For each slice, record what changed, why the design fits, and how it was verified. That gives each commit a clear purpose and review boundary.

### 1. Identity and the login screen

1. **`GET /api/v1/auth/me`** establishes the shared authentication dependency and the current-user response.
2. **React login screen** submits to the existing login endpoint, then loads `/me`. The screen holds the token in memory and returns to sign-in on expiry, sign-out, or reload.
3. **Account creation** uses a separate form and `POST /api/v1/auth/register`. The API and terminal command share the same account creation logic. The browser returns to sign-in on success, and failed sign-in uses a shared alert with a **Create account** action.
4. **Google sign-in** uses a Google account picker and a short-lived, one-use browser challenge. FastAPI verifies the Google ID token, matches the stable Google subject, and issues the existing Libby JWT. Existing password accounts keep their original sign-in method when emails match. Account linking is a separate feature. [Google ID token verification](https://developers.google.com/identity/gsi/web/guides/verify-google-id-token)

### 2. Read-only catalogue

1. **`GET /api/v1/documents`** lists published notes and e-books for every signed-in reader. It returns metadata ordered by title and then UUID, with `next_offset` for the next page. PostgreSQL defaults new document rows to draft and indexes published titles for this query. The shared authentication dependency returns account identity fields to protected routes and keeps password hash reads in the login flow.
2. **`GET /api/v1/documents/{id}`** returns metadata for one readable document. Reuse visibility rules from the list so the two endpoints agree about what a member can see.

### 3. Admin uploads and member reading

1. **Roles and authorization.** Add a migration that gives existing accounts the `member` role and allows an operator to grant `admin` from the terminal. Add a reusable admin permission check so upload routes can enforce it on the server.
2. **`POST /api/v1/documents`** lets an admin upload a PDF as a draft. The API reserves a version in PostgreSQL before writing to private S3-compatible storage. The uploader and `Idempotency-Key` identify a retry. The stored timestamp records when the file was confirmed. An operator can reconcile a pending version against its stored object.
3. **`POST /api/v1/documents/{document_id}/publish`** lets an admin publish a draft. The API checks the latest version's upload record and confirms the private object before changing catalogue visibility. Once a document is published, repeat requests return its metadata.
4. **`GET /api/v1/documents/{document_id}/download`** checks the reader's session and the document's publication status. FastAPI fetches and verifies the latest confirmed PDF, then returns it as a download. This uses the existing 10 MiB limit and keeps SeaweedFS reachable only on the internal Docker network. Short-lived signed URLs are an option when deployment provides a browser-reachable object store.
5. **Reading progress.** The in-app PDF reader requests `GET /api/v1/documents/{document_id}/download?include_progress=true` to load the file, version, page count, and saved page. `PUT /api/v1/documents/{document_id}/progress` validates the page against the current confirmed version and saves it for the signed-in account. Progress is keyed by account and version so a replacement PDF starts with its own position.

### 4. Shared study sessions

1. **`POST /api/v1/study-rooms`** lets an authenticated reader name a room, enter a description of up to 500 characters, and choose Public or Private. The room and host membership are committed together. The host's `Idempotency-Key` makes retrying the same details safe. Existing rooms and older clients that omit visibility use Public. Older clients can also omit the description.
2. **Discover and request to join rooms.** `GET /api/v1/study-rooms` returns open public rooms and the caller’s rooms with their own access status. A private room appears only to its members. A direct request to join a private room returns the same response as a request for a missing room. Readers request access to an open public room, and its host reviews pending requests. Approval saves the request decision and membership together. A host can pause new requests for a public room and temporarily hide it from discovery while members keep access.
3. **Read room details.** `GET /api/v1/study-rooms/{room_id}` checks the caller’s membership before returning room details and a page of the roster. The UI polls this endpoint while the room view is open.
4. **Start a shared timer.** `POST /api/v1/study-rooms/{room_id}/timer/start` lets the host start a 25-minute round. PostgreSQL stores a pair of timestamps on the room, and a row lock ensures concurrent starts reuse the running round. Libby refreshes the UTC timer window and server time with the room's existing polling. The countdown uses elapsed time in the browser so each member's device clock can be set differently.
5. **Share an open public room.** The host sees a copyable code in the room view. The code encodes the existing room ID and `PUT /api/v1/study-rooms/join-by-code` uses the same availability, approval, and retry rules as directory requests.
6. **Invite a reader to a private room.** The host enters the reader's registered email. PostgreSQL stores one invitation per room and recipient. The top-right Notifications panel loads the recipient's pending invitations on open and refresh. Accepting an invitation and creating membership happen in one transaction.
7. **Share a board.** Room members can draw and add text on a common 900 × 480 coordinate grid. Each completed mark has its own UUID, so a retry leaves one copy. PostgreSQL orders edits by room revision. While a room is open, the board requests changes since its last revision every 1.5 seconds. Undo removes the author’s own mark and keeps a record of the deletion so other browsers can remove it too.

### 5. Document Q&A

1. **Index a document version.** Publication queues the confirmed version in the same PostgreSQL transaction. The Dockerized worker verifies the file from private storage and extracts text by its original page number. Jobs are keyed by version and page text is keyed by version and page. A timed claim lets a replacement worker resume interrupted jobs, and the claim attempt prevents an earlier worker from overwriting the result. Storage failures and parsing timeouts can be retried up to three total attempts. Successful page writes and job completion commit together. The parser runs with a 60-second deadline and an 8 MiB extracted-text limit per PDF.
2. **Find passages in a PDF.** `POST /api/v1/documents/{id}/search` checks the reader's session and requires the current published version. PostgreSQL filters page text by version and ranks keyword matches with `ts_rank_cd` using its English search configuration. Long pages are searched in overlapping sections, with one result per original page. The route returns bounded excerpts and the index status. [PostgreSQL ranking](https://www.postgresql.org/docs/17/textsearch-controls.html#TEXTSEARCH-RANKING)
3. **Answer questions with page citations.** `POST /api/v1/documents/{id}/questions` reuses the current-version check and retrieves up to five excerpts. If the full question matches no page, retrieval tries its individual terms. The API closes the database session before calling the configured Groq or Gemini provider. It sends the question and excerpts as data under fixed instructions and requests structured answer text and page numbers. FastAPI builds citations from the retrieved excerpts and rejects unknown pages. Missing evidence and provider quota limits have distinct responses. [Groq structured outputs](https://console.groq.com/docs/structured-outputs) · [Gemini structured outputs](https://aistudio.google.com/docs/structured-output)
4. **Ask from the reader.** The collapsible **Ask this PDF** panel uses the open document's version and displays one answer at a time. Its citation buttons use the reader's page navigation and save the cited page as reading progress.

### 6. Mobile and focus mode

1. **Mobile client.** Reuse the versioned API and choose device-appropriate session storage as a separate feature.
2. **Focus timer.** Start with an in-app timer and evaluate device-level restrictions separately for each platform because they depend on system permissions and distribution.

## Production decisions

Plan these alongside the relevant feature and complete them before that feature is exposed to real users.

- **Access and sessions.** Serve through HTTPS, rate-limit login and registration, and keep passwords, tokens, and signing keys out of logs. Keep account and document access checks server-side. If the web app needs persistent sign-in, treat a same-origin cookie session as its own slice and include logout, `Secure`, `HttpOnly`, `SameSite`, and CSRF protection in its design. [OWASP session management guidance](https://cheatsheetseries.owasp.org/cheatsheets/Session_Management_Cheat_Sheet.html)
- **Database changes.** Run migrations once per deployment with a dedicated migration role and give the API a lower-privilege runtime role. Use foreign keys and uniqueness constraints for invariants. Test changes against a fresh database and an existing one, and keep schema changes compatible with the previous release during a rollout.
- **Operations.** Keep secrets in deployment configuration. Use readiness checks and structured logs to diagnose failures. Back up PostgreSQL and document storage, and verify that both restore together with document links intact. [PostgreSQL backup and restore](https://www.postgresql.org/docs/current/backup.html)
