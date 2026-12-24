# Libby

## Run Locally

Start Docker Desktop in Linux containers mode, or use Docker Engine with the Compose plugin. Run these commands in PowerShell.

```powershell
git clone --branch dev https://github.com/saiyan66/Lib.git
cd Lib
Copy-Item .env.example .env
docker run --rm python:3.13-slim python -c "import secrets; print(secrets.token_hex(32))"
```

On macOS or Linux, use `cp .env.example .env` in place of `Copy-Item`. Paste the generated value after `JWT_SECRET=` in `.env`, then start the app.

```bash
docker compose up --build --wait
```

Open [Libby](http://localhost:8080) or the [API docs](http://localhost:8080/api/docs). For PDF answers, set `GROQ_API_KEY`, or set `DOCUMENT_QA_PROVIDER=gemini` and `GEMINI_API_KEY` in `.env` before starting.

### Login API

Register once, then sign in and use the returned token to call `/me`.

```powershell
$auth = 'http://localhost:8080/api/v1/auth'
$body = @{ email = 'reader@example.com'; password = 'local-reader-passphrase' } | ConvertTo-Json

Invoke-RestMethod "$auth/register" -Method Post -ContentType 'application/json' -Body $body
$session = Invoke-RestMethod "$auth/login" -Method Post -ContentType 'application/json' -Body $body
Invoke-RestMethod "$auth/me" -Headers @{ Authorization = "Bearer $($session.access_token)" }
```

## Screenshots

[![Study room landing with the quiet greeting, a PDF shelf, and the At the table panel](docs/ui-preview/reader.png)](docs/ui-preview/reader.png)

<p>
  <a href="docs/ui-preview/study-room.png"><img src="docs/ui-preview/study-room.png" width="360" alt="Public study room with a shared timer, room code, and member list"></a>
  <a href="docs/ui-preview/invitations.png"><img src="docs/ui-preview/invitations.png" width="360" alt="Notifications inbox with a private room invitation ready to accept or decline"></a>
</p>
<p>
  <a href="docs/ui-preview/ask-pdf.png"><img src="docs/ui-preview/ask-pdf.png" width="360" alt="Ask this PDF with a sample answer and a citation to page 2"></a>
  <a href="docs/ui-preview/admin.png"><img src="docs/ui-preview/admin.png" width="360" alt="Manage documents with a sample draft PDF ready to upload"></a>
</p>
