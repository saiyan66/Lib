# Libby

A Docker Compose scaffold for a library of digital notes and e-books. React and TypeScript provide the web client, FastAPI serves the API, and PostgreSQL provides persistent storage. The web app supports sign-in and shows the API and database status.

## Temporary UI preview

The reader workspace and admin upload form are shown with sample data.

<p>
  <a href="docs/ui-preview/reader.png"><img src="docs/ui-preview/reader.png" width="360" alt="Reader workspace with a study session preview and a shelf of published PDFs"></a>
  <a href="docs/ui-preview/admin.png"><img src="docs/ui-preview/admin.png" width="360" alt="Manage documents view with title, document type, and PDF upload fields"></a>
</p>

## Run locally

Start Docker Desktop in Linux containers mode, or use Docker Engine with the Compose plugin. Run these commands from the repository root in PowerShell.

```powershell
if (-not (Test-Path .env)) { Copy-Item .env.example .env }
docker run --rm python:3.13-slim python -c "import secrets; print(secrets.token_hex(32))"
```

On macOS or Linux, use `cp -n .env.example .env` for the first line. On first setup, copy the generated key into `JWT_SECRET` in `.env`. Then start the stack.

```sh
docker compose up --build --wait
```

Docker builds both applications. A one-off `migrate` container uses the backend image to run `alembic upgrade head` after PostgreSQL is ready. FastAPI starts after the migration succeeds.

- [Web app](http://localhost:8080)
- [Interactive API docs](http://localhost:8080/api/docs)
- [API liveness](http://localhost:8080/api/health) returns `200` when FastAPI is responding.
- [Database readiness](http://localhost:8080/api/ready) runs `SELECT 1` and returns `503` when PostgreSQL is unavailable.

`WEB_PORT` in `.env` sets the local port. The example password is for local development. Compose passes the database settings to the API and database containers. The `POSTGRES_*` settings initialize an empty database volume. Changing them later requires updating the existing database or initializing a fresh volume.

```sh
docker compose ps
docker compose logs -f web api migrate db
docker compose down
```

`docker compose down` stops the stack and keeps the named PostgreSQL volume. Run `docker compose up --build --wait` again after changing the application code.

## Create an account and sign in

Open the [web app](http://localhost:8080) and select **Create account**. Enter your email and confirm your password. Once the account is created, sign in with those credentials. The browser uses the login token to fetch the current account from `/me`. The session lives in memory, so signing out, reloading, or reaching the token's expiry returns you to the sign-in form.

You can also create an account using the terminal. Both methods use the same password policy and store an Argon2id hash.

```sh
docker compose exec api python -m app.auth.create_user reader@example.com
```

In the [interactive API docs](http://localhost:8080/api/docs), `POST /api/v1/auth/register` creates the account and returns `201` with its `id` and `email`. An existing email returns `409`. Submit your credentials to `POST /api/v1/auth/login` to get a token. Both requests accept JSON.

```json
{
  "email": "reader@example.com",
  "password": "your-account-password"
}
```

A successful login is `200` and contains `access_token`, `token_type` set to `bearer`, and `expires_in` set to `900` seconds. The JWT identifies the account by its UUID. An unknown email, incorrect password, or inactive account returns `401` with the same message. The browser shows an alert with a **Create account** action.

In Swagger, copy `access_token`, click **Authorize**, and paste the token into the value field. Then execute `GET /api/v1/auth/me`. Swagger sends `Authorization: Bearer <access_token>`, and FastAPI verifies the token and looks up the active account in PostgreSQL. Expect `200` with your `id` and `email`, or `401` if the token is missing or has expired.

## Sign in with Google

Create or select a **Web application** client in the [Google Auth Platform console](https://console.cloud.google.com/auth/clients). Add `http://localhost` and `http://localhost:8080` as authorized JavaScript origins for local development. Use the actual port if `WEB_PORT` differs. Copy the public client ID into `GOOGLE_CLIENT_ID` in `.env`, start Compose, and open the app at that same `localhost` origin. [Google client setup](https://developers.google.com/identity/gsi/web/guides/get-google-api-clientid)

**Continue with Google** creates an account for a new Google identity and signs returning users in. If the email already belongs to an account, use its original sign-in method. The Google button appears when a client ID is configured.

Alembic revision `0003_add_google_signin` adds account identities and short-lived sign-in challenges. Its downgrade stops if Google-only accounts exist so those users keep their sign-in method.

## Grant admin access

Existing accounts and new sign-ups start as `member`. To promote an active account, copy its `id` from `GET /api/v1/auth/me` and run this command from the host terminal with access to Compose. Replace `ACCOUNT_UUID` with that ID.

```sh
docker compose exec api python -m app.auth.grant_admin ACCOUNT_UUID
```

The command can be repeated safely. Routes that use the `require_admin` dependency check the current role in PostgreSQL and return `403` for a signed-in member. A grant takes effect on the next protected request with a valid token. Alembic revision `0004_add_account_roles` adds the role column and its constraints. Downgrading that revision removes stored role assignments.

## Upload a draft PDF

Export Word documents to PDF before uploading them to Libby.

In the web app, sign in with an admin account and select **Manage documents**. Upload a title, document type, and PDF, then select **Publish** on the saved draft when it is ready. **Library** shows the updated shelf after publication. If an upload fails, **Retry upload** reuses the original file and request key while you are signed in.

Sign in as an administrator and authorize the token in [Swagger](http://localhost:8080/api/docs). Execute `POST /api/v1/documents` with a `title`, a `kind` of `note` or `ebook`, and a readable, unencrypted PDF up to 10 MiB. Set the `Idempotency-Key` header to a new UUID for each new document. In PowerShell, `[guid]::NewGuid()` generates one.

A successful `201` returns the draft document ID and its first version ID. The draft stays out of the reader catalogue until publication. Retry an interrupted upload with the same key, title, kind, and file to resume the same version. A different payload using that key returns `409`.

PostgreSQL stores the draft, uploader, size, checksum, and private object key. The `storage` service runs SeaweedFS on a separate Docker network with no host port. The `document_data` volume preserves the PDFs. `.env.example` shows the local bucket and credential settings. [SeaweedFS S3 quick start](https://github.com/seaweedfs/seaweedfs#quick-start)

An interrupted upload can leave a pending version in `document_versions` with `stored_at` unset. The command below checks the stored object against the reservation and confirms the version when they match. When the object is still missing, retry the original upload.

```sh
docker compose exec api python -m app.catalog.reconcile_upload VERSION_UUID
```

## Publish a draft

In Swagger, authorize with an admin token and run `POST /api/v1/documents/{document_id}/publish` with the `id` from the upload response. The API checks the latest version's upload record and confirms the PDF in private storage before publishing. A `200` returns the document's catalogue metadata. Signed-in readers can then find it in the list and detail endpoints. Repeating a successful publish returns the same metadata.

A `409` means there is no confirmed PDF to publish. Retry or reconcile the upload first, then publish again. A `503` indicates that a database or storage check failed.

## Browse the catalogue

Select **Read** on a published title in the web app to open its PDF. Use **Previous page** and **Next page** to read. Libby saves your page as you navigate and restores it the next time you open that PDF. Each account and PDF version has its own saved position. **Download PDF** saves a copy to your device.

After authorizing in Swagger, run `GET /api/v1/documents`. Every signed-in reader sees the same published titles. Each item has `id`, `title`, and `kind` (`note` or `ebook`). Results are ordered by title and then UUID. Pass `limit` from 1 to 100 (default 20) and use the returned `next_offset` as `offset` for the next page. A new library returns `{"items": [], "next_offset": null}`.

Copy an `id` from the list into `GET /api/v1/documents/{document_id}` to fetch that document's metadata. A published document returns `200` with `id`, `title`, and `kind`. Draft and missing documents both return `404`. Requests without a valid session return `401`, and a malformed UUID returns `422` for a signed-in reader.

To download a published PDF, use the same document `id` and access token with `GET /api/v1/documents/{document_id}/download` in Swagger. The response contains the PDF file and uses the document UUID as its filename. FastAPI fetches the confirmed version from private storage and checks its size and checksum before returning it. A draft, missing document, or document without a confirmed version returns `404`. If a confirmed file is missing or fails verification, the API returns `503`.

Run the catalogue integration tests from a separate PowerShell window. The Compose project below uses a dedicated test database and fixture records.

```powershell
$env:WEB_PORT = '18084'
$env:POSTGRES_DB = 'library_catalogue_test'
docker compose -p library-catalogue-test up --build --wait
Get-Content -Raw backend/tests/test_catalogue.py | docker compose -p library-catalogue-test exec -T api python - -v
docker compose -p library-catalogue-test down --volumes
```

## Create a study room

Sign in, open **Study sessions**, enter a room name, and select **Create room**. Libby saves the room and adds you as its first member and host in a single transaction.

In Swagger, authorize with your access token and send a `name` and a UUID `Idempotency-Key` to `POST /api/v1/study-rooms`. Retrying with the same key and room name returns the original room.

## Find and join a study room

**Study sessions** shows rooms that are open to requests and rooms you belong to. Select **Request to join** on an open room. The status shows when your request is pending and when the host has approved or declined it.

If you host the room, **Review requests** lets you approve or decline each request. Approval saves the membership immediately. **Close room** pauses new requests and keeps the room visible to its members. **Reopen room** makes it discoverable again.

Hosts and approved members can select **Open room** to see the member roster. In Swagger, `GET /api/v1/study-rooms/{room_id}` uses the access token to check room membership before returning the room details.

## Use the shared study timer

Open a room from **Study sessions**. As the host, select **Start timer** to start a 25-minute round. Approved members see the same countdown when their room view refreshes, even if they open it midway through. The host can start another round when the countdown reaches zero.

To try the API directly:

1. Open [Swagger](http://localhost:8080/api/docs) and authorize with the room host's access token.
2. Send `POST /api/v1/study-rooms/{room_id}/timer/start` with the room ID. The response contains the UTC start and end times for a 25-minute round. Repeating the call during the round returns the same times.
3. As the host or an approved member, call `GET /api/v1/study-rooms/{room_id}` to read `timer` and `server_time`. Rooms that have never started a round return `timer: null`.

## Project layout

- `frontend/` contains the React app, its Vite build, and the Nginx configuration. The sign-in screen and its API calls live in `frontend/src/features/auth/`.
- `backend/app/auth/` contains registration, login, and current-account endpoints, plus JWT validation and terminal account creation.
- `backend/app/catalog/` contains the document model and catalogue list and detail endpoints.
- `backend/app/study/` contains study room creation, discovery, join requests, and member access.
- `backend/alembic/` contains the database migration setup and schema revisions.
- `compose.yaml` defines the web, API, database, and one-off migration services.
- [Architecture and delivery phases](docs/architecture.md) covers the folder layout, next endpoint, and planned features.
