# Libby

## Run locally

Start Docker Desktop in Linux containers mode or use Docker Engine with the Compose plugin. From the repository root, run this first-time setup in PowerShell.

```powershell
if (-not (Test-Path .env)) { Copy-Item .env.example .env }
docker run --rm python:3.13-slim python -c "import secrets; print(secrets.token_hex(32))"
```

On macOS or Linux, use `cp -n .env.example .env` for the first line. Paste the generated value into `JWT_SECRET` in `.env`.

For PDF answers, set `GROQ_API_KEY` in `.env`, or set `DOCUMENT_QA_PROVIDER=gemini` and `GEMINI_API_KEY`.

```sh
docker compose up --build --wait
```

Open [Libby](http://localhost:8080).

## Screenshots

[![Ask this PDF with a sample answer and a citation to page 2](docs/ui-preview/ask-pdf.png)](docs/ui-preview/ask-pdf.png)

<p>
  <a href="docs/ui-preview/reader.png"><img src="docs/ui-preview/reader.png" width="360" alt="Study room with a running shared countdown and a list of members"></a>
  <a href="docs/ui-preview/admin.png"><img src="docs/ui-preview/admin.png" width="360" alt="Manage documents view with title, document type, and PDF upload fields"></a>
</p>
