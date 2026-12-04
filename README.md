# Libby

A Docker Compose scaffold for a library of digital notes and e-books. React and TypeScript provide the web client, FastAPI serves the API, and PostgreSQL provides persistent storage. The web app supports sign-in and shows the API and database status.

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

## Browse the catalogue

After authorizing in Swagger, run `GET /api/v1/documents`. Every signed-in reader sees the same published titles. Each item has `id`, `title`, and `kind` (`note` or `ebook`). Results are ordered by title and then UUID. Pass `limit` from 1 to 100 (default 20) and use the returned `next_offset` as `offset` for the next page. A new library returns `{"items": [], "next_offset": null}`.

Run the catalogue integration tests from a separate PowerShell window. The Compose project below uses a dedicated test database and fixture records.

```powershell
$env:WEB_PORT = '18084'
$env:POSTGRES_DB = 'library_catalogue_test'
docker compose -p library-catalogue-test up --build --wait
Get-Content -Raw backend/tests/test_catalogue.py | docker compose -p library-catalogue-test exec -T api python - -v
docker compose -p library-catalogue-test down --volumes
```

## Project layout

- `frontend/` contains the React app, its Vite build, and the Nginx configuration. The sign-in screen and its API calls live in `frontend/src/features/auth/`.
- `backend/app/auth/` contains registration, login, and current-account endpoints, plus JWT validation and terminal account creation.
- `backend/app/catalog/` contains the document model and catalogue list endpoint.
- `backend/alembic/` contains the database migration setup and schema revisions.
- `compose.yaml` defines the web, API, database, and one-off migration services.
- [Architecture and delivery phases](docs/architecture.md) covers the folder layout, next endpoint, and planned features.
