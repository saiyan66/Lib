# Lib2.0

A Docker Compose scaffold for a library of digital notes and e-books. React and TypeScript provide the web client, FastAPI serves the API, and PostgreSQL provides persistent storage. The starter page checks the live connection from the browser through the API to PostgreSQL.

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

## Try the login API

Create an account using the terminal. The command prompts for a password of 15 to 128 characters and stores an Argon2id hash.

```sh
docker compose exec api python -m app.auth.create_user reader@example.com
```

Open [interactive API docs](http://localhost:8080/api/docs), select `POST /api/v1/auth/login`, and enter the account details. The request accepts JSON.

```json
{
  "email": "reader@example.com",
  "password": "your-account-password"
}
```

A successful response is `200` and contains `access_token`, `token_type` set to `bearer`, and `expires_in` set to `900` seconds. The JWT identifies the account by its UUID. An unknown email, incorrect password, or inactive account returns `401` with the same message. The planned `GET /api/v1/auth/me` endpoint will verify a token and return the current account for the React login screen.

## Project layout

- `frontend/` contains the React status page, its Vite build, and the Nginx configuration.
- `backend/app/auth/` contains the user model, login endpoint, and account creation command.
- `backend/alembic/` contains the database migration setup and schema revisions.
- `compose.yaml` defines the web, API, database, and one-off migration services.
- [Architecture and delivery phases](docs/architecture.md) covers the folder layout, next endpoint, and planned features.
