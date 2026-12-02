# Digital Library

A Docker Compose scaffold for a library of digital notes and e-books. React and TypeScript provide the web client, FastAPI serves the API, and PostgreSQL provides persistent storage. The starter page checks the live connection from the browser through the API to PostgreSQL.

## Run locally

Start Docker Desktop in Linux containers mode, or use Docker Engine with the Compose plugin. Run these commands from the repository root in PowerShell.

```powershell
if (-not (Test-Path .env)) { Copy-Item .env.example .env }
docker compose up --build --wait
```

On macOS or Linux, use `cp -n .env.example .env` to create the local env file, then run the same Compose command. Docker builds both applications, so the host needs only Docker and Compose.

- [Web app](http://localhost:8080)
- [Interactive API docs](http://localhost:8080/api/docs)
- [API liveness](http://localhost:8080/api/health) returns `200` when FastAPI is responding.
- [Database readiness](http://localhost:8080/api/ready) runs `SELECT 1` and returns `503` when PostgreSQL is unavailable.

`WEB_PORT` in `.env` sets the local port. The example password is for local development. Compose passes the database settings to the API and database containers. The `POSTGRES_*` settings initialize an empty database volume. Changing them later requires updating the existing database or initializing a fresh volume.

```sh
docker compose ps
docker compose logs -f web api db
docker compose down
```

`docker compose down` stops the stack and keeps the named PostgreSQL volume. Run `docker compose up --build --wait` again after changing the application code.

## Project layout

- `frontend/` contains the React status page, its Vite build, and the Nginx configuration.
- `backend/` contains the FastAPI app and PostgreSQL readiness check.
- `compose.yaml` defines the three services and their health checks.
- [Architecture and build order](docs/architecture.md) covers the stack decision and the planned features.
