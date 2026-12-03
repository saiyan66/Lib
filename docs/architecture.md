# Digital Library architecture

Keep React, FastAPI, and PostgreSQL. Start with one FastAPI application organized around accounts, the library catalogue, study sessions, and document Q&A. These areas can share database transactions and authorization rules while the product takes shape. Run the frontend, API, and database in separate containers. Add an ingestion worker when uploads require durable background processing.

## Stack decision

- **FastAPI** fits a React app that will also serve mobile clients. It produces an OpenAPI contract and keeps document ingestion and Q&A close to the Python tooling that will handle them. The project will need to choose its authentication and admin workflows. 
- **Django** is worth choosing if built-in staff administration and user management are the main way to ship the first release faster. Its admin can give staff a working catalogue interface early while React serves readers. 
- **NestJS** is a good fit if the team wants TypeScript across the frontend and backend and prefers Nest's module conventions. Factor in how the team would run document extraction and indexing.
- **Firebase** has a no-cost Spark plan for some products. Cloud Storage for Firebase requires a Blaze billing account, with no-cost usage where eligible. Firebase SQL Connect uses managed PostgreSQL with separate Cloud SQL billing. Self-hosted PostgreSQL under Compose is a closer fit for the local development setup. [Firebase pricing plans](https://firebase.google.com/docs/projects/billing/firebase-pricing-plans) · [Cloud Storage billing](https://firebase.google.com/docs/storage/faqs-storage-changes-announced-sept-2024) · [SQL Connect pricing](https://firebase.google.com/docs/sql-connect/pricing)

## Running today

```mermaid
flowchart LR
    Browser -->|localhost 8080| Web["Nginx and React"]
    Web -->|"/api/*"| API["FastAPI"]
    API -->|"Login lookup and readiness query"| DB[(PostgreSQL)]
    DB --- Volume[(Docker volume)]
```

Nginx serves the frontend and proxies `/api/` on the same origin. FastAPI and PostgreSQL communicate on the Compose network. The host publishes only the web port, bound to loopback for local development. A one-off migration container applies Alembic revisions before the API starts.

## Build order

1. **Accounts and login.** Start with the `users` migration and `POST /api/v1/auth/login`. The next stage adds the login screen. Add JWT validation and member and admin permissions as the API gains protected routes. Put product endpoints under `/api/v1` so the web and mobile clients can use the same contract.
2. **Admin upload and member reading.** Start with PDF and a private S3-compatible object store. Store metadata, access rules, and an object key for each document version in PostgreSQL. Validate allowed formats and upload sizes. Check permissions before issuing short-lived read links. Once a member can find and open a document, add bookmarks and reading progress.
3. **Study sessions.** Persist rooms, membership, and the timer's start and end in PostgreSQL. Start with joined rooms and a shared timer. Add authenticated WebSockets when live presence or chat is needed. Add a message broker when multiple API processes need to share real-time events.
4. **Document Q&A.** Run extraction and indexing in a worker container with retries tracked per document version. Store extracted text with page references. Retrieve only excerpts the user can read, scoped to the selected document. Send those excerpts to the model and return page citations. Start with PostgreSQL full-text search and evaluate pgvector if semantic retrieval improves the answers. [pgvector](https://github.com/pgvector/pgvector)
5. **Mobile and focus mode.** Reuse the API for catalogue, reading, and sessions. Start with an in-app timer and notification controls. Evaluate device-level restrictions separately for each platform because they depend on system permissions and distribution.
