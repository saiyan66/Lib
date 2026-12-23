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

[![Study room landing with the quiet greeting, a PDF shelf, and the At the table panel](docs/ui-preview/reader.png)](docs/ui-preview/reader.png)

<p>
  <a href="docs/ui-preview/study-room.png"><img src="docs/ui-preview/study-room.png" width="260" alt="Joined study room with a running shared countdown and its members"></a>
  <a href="docs/ui-preview/ask-pdf.png"><img src="docs/ui-preview/ask-pdf.png" width="260" alt="Ask this PDF with a sample answer and a citation to page 2"></a>
  <a href="docs/ui-preview/admin.png"><img src="docs/ui-preview/admin.png" width="260" alt="Manage documents view with title, document type, and PDF upload fields"></a>
</p>
