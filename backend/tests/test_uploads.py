"""Run in a disposable Compose project with PGDATABASE=library_upload_test."""

import json
import os
import secrets
import subprocess
import sys
import unittest
from base64 import b64encode
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
from io import BytesIO
from time import monotonic, sleep
from urllib.error import HTTPError
from urllib.request import Request, urlopen
from uuid import uuid4

import psycopg
from pypdf import PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject


def open_response(path, payload=None, headers=None):
    try:
        return urlopen(Request(f"http://web/api/v1/{path}", payload, headers or {}), timeout=30)
    except HTTPError as error:
        return error


def request(path, payload=None, headers=None):
    with open_response(path, payload, headers) as response:
        return response.status, response.read()


def blank_pdf(pages=1):
    pdf = b"%PDF-1.4\n"
    kids = " ".join(f"{index} 0 R" for index in range(3, pages + 3))
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        f"<< /Type /Pages /Count {pages} /Kids [{kids}] >>".encode(),
    ] + [
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 72 72] >>",
    ] * pages
    offsets = []
    for number, content in enumerate(objects, 1):
        offsets.append(len(pdf))
        pdf += f"{number} 0 obj\n".encode() + content + b"\nendobj\n"
    xref = len(pdf)
    size = len(objects) + 1
    pdf += f"xref\n0 {size}\n0000000000 65535 f \n".encode()
    pdf += b"".join(f"{offset:010d} 00000 n \n".encode() for offset in offsets)
    return pdf + f"trailer\n<< /Size {size} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode()


def pdf_with_text(pages=("First page text", "", "Third page text")):
    writer = PdfWriter()
    for text in pages:
        page = writer.add_blank_page(200, 200)
        if text:
            page[NameObject("/Resources")] = DictionaryObject({
                NameObject("/Font"): DictionaryObject({
                    NameObject("/F1"): DictionaryObject({
                        NameObject("/Type"): NameObject("/Font"),
                        NameObject("/Subtype"): NameObject("/Type1"),
                        NameObject("/BaseFont"): NameObject("/Helvetica"),
                    }),
                }),
            })
            contents = DecodedStreamObject()
            contents.set_data(f"BT /F1 12 Tf 10 100 Td ({text}) Tj ET".encode())
            page.replace_contents(contents)

    buffer = BytesIO()
    writer.write(buffer)
    return buffer.getvalue()


class UploadTests(unittest.TestCase):
    def setUp(self):
        if os.environ.get("PGDATABASE") != "library_upload_test":
            raise RuntimeError("Use the dedicated library_upload_test database")
        self.title = f"PDF fixture {uuid4()}"
        self.file = blank_pdf()

    def account(self, admin=False):
        email = f"upload-{uuid4()}@example.com"
        payload = json.dumps({"email": email, "password": secrets.token_urlsafe(24)}).encode()
        headers = {"Content-Type": "application/json"}
        status, body = request("auth/register", payload, headers)
        self.assertEqual(status, 201)
        user_id = json.loads(body)["id"]
        if admin:
            with psycopg.connect() as connection:
                connection.execute("UPDATE users SET role = 'admin' WHERE id = %s", (user_id,))
        status, body = request("auth/login", payload, headers)
        self.assertEqual(status, 200)
        return user_id, json.loads(body)["access_token"]

    def upload(self, token=None, *, key=None, data=None, title=None):
        boundary = uuid4().hex
        headers = {"Content-Type": f"multipart/form-data; boundary={boundary}", "Idempotency-Key": key or str(uuid4())}
        if token:
            headers["Authorization"] = f"Bearer {token}"
        content = self.file if data is None else data
        fields = {"title": title or self.title, "kind": "note"}
        payload = b"".join(
            f'--{boundary}\r\nContent-Disposition: form-data; name="{field}"\r\n\r\n{value}\r\n'.encode()
            for field, value in fields.items()
        )
        payload += (
            f'--{boundary}\r\nContent-Disposition: form-data; name="file"; filename="note.pdf"\r\n'
            "Content-Type: application/pdf\r\n\r\n"
        ).encode() + content + f"\r\n--{boundary}--\r\n".encode()
        return request("documents", payload, headers)

    def publish(self, document_id, token=None):
        headers = {"Authorization": f"Bearer {token}"} if token else {}
        return request(f"documents/{document_id}/publish", payload=b"", headers=headers)

    def test_only_admins_can_upload(self):
        _, member = self.account()
        self.assertEqual(self.upload()[0], 401)
        self.assertEqual(self.upload(member)[0], 403)

    def test_retries_create_one_private_draft_version(self):
        from app.catalog.storage import BUCKET, s3_client

        user_id, admin = self.account(admin=True)
        key = str(uuid4())
        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(lambda _: self.upload(admin, key=key), range(2)))
        self.assertEqual([status for status, _ in results], [201, 201], results)
        body = json.loads(results[0][1])
        self.assertEqual(json.loads(results[1][1]), body)
        self.assertFalse(body["is_published"])
        self.assertEqual(self.upload(admin, key=key, title="Changed title")[0], 409)
        self.assertEqual(
            request(f"documents/{body['id']}", headers={"Authorization": f"Bearer {admin}"})[0], 404,
        )
        with psycopg.connect() as connection:
            rows = connection.execute(
                "SELECT storage_key, uploaded_by_id::text, stored_at IS NOT NULL FROM document_versions WHERE document_id = %s",
                (body["id"],),
            ).fetchall()
        self.assertEqual(len(rows), 1)
        storage_key, uploader, stored = rows[0]
        self.assertEqual((uploader, stored), (user_id, True))
        with s3_client().get_object(Bucket=BUCKET, Key=storage_key)["Body"] as stored_pdf:
            self.assertEqual(stored_pdf.read(), self.file)
        with self.assertRaises(HTTPError) as unauthorized:
            urlopen(f"http://storage:8333/{BUCKET}/{storage_key}", timeout=5)
        self.assertEqual(unauthorized.exception.code, 403)

    def test_invalid_or_oversized_file_is_rejected(self):
        _, admin = self.account(admin=True)
        self.assertEqual(self.upload(admin, data=b"%PDF-1.4\nnot a real PDF")[0], 422)
        self.assertEqual(self.upload(admin, data=self.file.replace(b"/Pages 2 0 R", b"/Nodes 2 0 R"))[0], 422)
        for length in (10 * 1024 * 1024 + 1, 11 * 1024 * 1024 + 1):
            self.assertEqual(self.upload(admin, data=b"x" * length)[0], 413)

    def test_retries_and_reconciliation_can_confirm_an_existing_object(self):
        from app.catalog.storage import BUCKET, s3_client

        _, admin = self.account(admin=True)
        key = str(uuid4())
        status, body = self.upload(admin, key=key)
        self.assertEqual(status, 201, body)
        version_id = json.loads(body)["version_id"]

        with psycopg.connect() as connection:
            connection.execute("UPDATE document_versions SET stored_at = NULL WHERE id = %s", (version_id,))
        self.assertEqual(self.upload(admin, key=key), (201, body))

        with psycopg.connect() as connection:
            connection.execute("UPDATE document_versions SET stored_at = NULL WHERE id = %s", (version_id,))
        result = subprocess.run(
            [sys.executable, "-m", "app.catalog.reconcile_upload", version_id],
            capture_output=True, text=True, timeout=30,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        with psycopg.connect() as connection:
            stored_at, storage_key = connection.execute(
                "SELECT stored_at, storage_key FROM document_versions WHERE id = %s", (version_id,),
            ).fetchone()
        self.assertIsNotNone(stored_at)

        s3_client().delete_object(Bucket=BUCKET, Key=storage_key)
        self.assertEqual(self.upload(admin, key=key), (201, body))
        self.assertEqual(s3_client().head_object(Bucket=BUCKET, Key=storage_key)["ContentLength"], len(self.file))

    def test_publish_requires_admin_and_an_existing_document(self):
        _, admin = self.account(admin=True)
        _, member = self.account()
        document_id = uuid4()
        self.assertEqual(self.publish(document_id)[0], 401)
        self.assertEqual(self.publish(document_id, member)[0], 403)
        self.assertEqual(self.publish(document_id, admin)[0], 404)

    def test_worker_indexes_published_versions_by_original_page_number(self):
        _, admin = self.account(admin=True)
        examples = (
            (pdf_with_text(), "ready", [(1, "First page text"), (3, "Third page text")]),
            (blank_pdf(), "no_text", []),
        )
        for content, expected_status, expected_pages in examples:
            with self.subTest(status=expected_status):
                status, body = self.upload(admin, data=content)
                self.assertEqual(status, 201, body)
                upload = json.loads(body)
                version_id = upload["version_id"]
                with psycopg.connect() as connection:
                    self.assertIsNone(connection.execute(
                        "SELECT status FROM document_index_jobs WHERE version_id = %s", (version_id,),
                    ).fetchone())

                for _ in range(2):
                    self.assertEqual(self.publish(upload["id"], admin)[0], 200)

                deadline = monotonic() + 20
                with psycopg.connect(autocommit=True) as connection:
                    while True:
                        job = connection.execute(
                            "SELECT status, attempts FROM document_index_jobs WHERE version_id = %s", (version_id,),
                        ).fetchone()
                        if job is None or job[0] in {"ready", "failed", "no_text"} or monotonic() >= deadline:
                            break
                        sleep(0.2)
                    rows = connection.execute(
                        "SELECT page_number, text FROM document_page_text WHERE version_id = %s ORDER BY page_number",
                        (version_id,),
                    ).fetchall()
                self.assertEqual(job, (expected_status, 1))
                self.assertEqual(rows, expected_pages)

    def test_search_ranks_excerpts_from_only_the_current_published_pdf(self):
        _, admin = self.account(admin=True)
        _, reader = self.account()

        def upload_pdf(pages):
            status, body = self.upload(admin, data=pdf_with_text(pages))
            self.assertEqual(status, 201, body)
            return json.loads(body)

        def search(document, *, token=reader, **changes):
            payload = {"version_id": document["version_id"], "query": "binary search", **changes}
            headers = {"Content-Type": "application/json"}
            if token:
                headers["Authorization"] = f"Bearer {token}"
            with open_response(f"documents/{document['id']}/search", json.dumps(payload).encode(), headers) as response:
                return response.status, response.headers, json.load(response)

        def wait_for_index(document):
            deadline = monotonic() + 20
            while True:
                status, headers, result = search(document)
                self.assertEqual(status, 200, result)
                if result["index_status"] not in {"pending", "processing"} or monotonic() >= deadline:
                    return headers, result
                self.assertEqual(result["items"], [])
                sleep(0.2)

        document = upload_pdf((
            "Binary search needs sorted data.",
            "",
            "Working notes. " * 800 + "Binary search halves the range. Binary search repeats the comparison.",
        ))
        draft = upload_pdf(("Binary search in a private draft.",))
        other = upload_pdf(("Binary search on another document. " * 10,))
        self.assertEqual(search(document, token=None)[0], 401)
        self.assertEqual(search(document)[0], 404)
        self.assertEqual(self.publish(other["id"], admin)[0], 200)
        self.assertEqual(wait_for_index(other)[1]["index_status"], "ready")
        self.assertEqual(self.publish(document["id"], admin)[0], 200)

        headers, result = wait_for_index(document)
        self.assertEqual(headers["Cache-Control"], "no-store")
        self.assertEqual(result["version_id"], document["version_id"])
        self.assertEqual(result["index_status"], "ready")
        self.assertEqual([item["page_number"] for item in result["items"]], [3, 1])
        self.assertIn("Binary search halves the range", result["items"][0]["excerpt"])
        self.assertNotIn("<b>", result["items"][0]["excerpt"])
        self.assertNotIn("another document", result["items"][1]["excerpt"])
        self.assertEqual(search(document, limit=1)[2]["items"], result["items"][:1])
        for query in ("unmatchedterm", "the and", "-binary"):
            self.assertEqual(search(document, query=query)[2]["items"], [])
        self.assertEqual(search(document, query="   ")[0], 422)
        self.assertEqual(search(document, limit=11)[0], 422)
        self.assertEqual(search(document, version_id=draft["version_id"])[0], 409)
        self.assertEqual(search(draft)[0], 404)

    def test_document_question_uses_only_retrieved_pages_and_validates_citations(self):
        from unittest.mock import patch
        from uuid import UUID

        from fastapi import HTTPException, Response

        from app.document_qa import provider
        from app.document_qa.routes import DocumentQuestion, answer_question

        _, admin = self.account(admin=True)
        _, reader = self.account()
        status, body = self.upload(admin, data=pdf_with_text((
            "Binary search halves the remaining range each step.", "", "An unrelated appendix.",
        )))
        self.assertEqual(status, 201, body)
        document = json.loads(body)
        path = f"documents/{document['id']}/questions"
        question = "How does binary search reduce comparisons?"
        payload = {"version_id": document["version_id"], "question": question}
        headers = {"Content-Type": "application/json", "Authorization": f"Bearer {reader}"}
        self.assertEqual(request(path, json.dumps(payload).encode(), {"Content-Type": "application/json"})[0], 401)
        self.assertEqual(request(path, json.dumps(payload).encode(), headers)[0], 404)
        self.assertEqual(self.publish(document["id"], admin)[0], 200)
        stale = {**payload, "version_id": str(uuid4())}
        self.assertEqual(request(path, json.dumps(stale).encode(), headers)[0], 409)

        unsupported = {**payload, "question": "Xylophonic astrophotography"}
        deadline = monotonic() + 20
        while True:
            status, body = request(path, json.dumps(unsupported).encode(), headers)
            self.assertEqual(status, 200, body)
            result = json.loads(body)
            if result["status"] != "index_unavailable" or monotonic() >= deadline:
                break
            sleep(0.2)
        self.assertEqual(result["status"], "insufficient_evidence")
        self.assertIsNone(result["answer"])
        self.assertEqual(result["citations"], [])

        document_id = UUID(document["id"])
        parsed = DocumentQuestion.model_validate(payload)
        model_text = {"answer": "It halves the remaining range each step.", "page_numbers": [1]}
        for selected in ("groq", "gemini"):
            with self.subTest(provider=selected), patch.multiple(
                provider, DOCUMENT_QA_PROVIDER=selected, GROQ_API_KEY="groq-test-key", GEMINI_API_KEY="gemini-test-key",
            ), patch.object(provider.requests, "post") as post:
                upstream = post.return_value.__enter__.return_value
                upstream.status_code = 200
                if selected == "groq":
                    field = "content"
                    output = {field: json.dumps(model_text)}
                    upstream.json.return_value = {"choices": [{"finish_reason": "stop", "message": output}]}
                else:
                    field = "text"
                    output = {field: json.dumps(model_text)}
                    upstream.json.return_value = {
                        "candidates": [{"finishReason": "STOP", "content": {"parts": [
                            {"thought": True, "text": "Provider reasoning"}, output,
                        ]}}],
                    }
                response = Response()
                answer = answer_question(document_id, parsed, response)
                self.assertEqual(response.headers["Cache-Control"], "no-store")
                self.assertEqual(answer.status, "answered")
                self.assertEqual(answer.answer, model_text["answer"])
                self.assertEqual([citation.page_number for citation in answer.citations], [1])

                post.assert_called_once()
                sent = post.call_args.kwargs["json"]
                if selected == "groq":
                    self.assertEqual(post.call_args.args[0], "https://api.groq.com/openai/v1/chat/completions")
                    self.assertEqual(post.call_args.kwargs["headers"], {"Authorization": "Bearer groq-test-key"})
                    self.assertEqual(sent["model"], "qwen/qwen3.8-27b")
                    self.assertTrue(sent["response_format"]["json_schema"]["strict"])
                    user_input = sent["messages"][1]["content"]
                else:
                    self.assertEqual(post.call_args.args[0], (
                        "https://generativelanguage.googleapis.com/v1beta/models/gemini-3.1-flash-lite:generateContent"
                    ))
                    self.assertEqual(post.call_args.kwargs["headers"], {"x-goog-api-key": "gemini-test-key"})
                    self.assertEqual(sent["generationConfig"]["responseMimeType"], "application/json")
                    user_input = sent["contents"][0]["parts"][0]["text"]
                self.assertEqual(json.loads(user_input), {
                    "question": question, "excerpts": [answer.citations[0].model_dump()],
                })

                output[field] = json.dumps({**model_text, "page_numbers": [999]})
                with self.assertRaises(HTTPException) as invalid:
                    answer_question(document_id, parsed, Response())
                self.assertEqual(invalid.exception.status_code, 502)

                output[field] = json.dumps({"answer": None, "page_numbers": []})
                self.assertEqual(answer_question(document_id, parsed, Response()).status, "insufficient_evidence")

                post.reset_mock()
                upstream.status_code = 429
                with self.assertRaises(HTTPException) as quota:
                    answer_question(document_id, parsed, Response())
                self.assertEqual(quota.exception.status_code, 429)
                post.assert_called_once()

                post.reset_mock()
                with patch.object(provider, f"{selected.upper()}_API_KEY", ""):
                    with self.assertRaises(HTTPException) as unavailable:
                        answer_question(document_id, parsed, Response())
                self.assertEqual(unavailable.exception.status_code, 503)
                post.assert_not_called()

    def test_publish_makes_a_draft_visible_and_can_be_repeated(self):
        _, admin = self.account(admin=True)
        _, member = self.account()
        headers = {"Authorization": f"Bearer {member}"}
        status, body = self.upload(admin)
        self.assertEqual(status, 201, body)
        document_id = json.loads(body)["id"]
        path = f"documents/{document_id}"
        self.assertEqual(request(path, headers=headers)[0], 404)

        with ThreadPoolExecutor(max_workers=2) as pool:
            responses = list(pool.map(lambda _: self.publish(document_id, admin), range(2)))
        expected = {"id": document_id, "title": self.title, "kind": "note"}
        for status, body in responses:
            self.assertEqual(status, 200, body)
            self.assertEqual(json.loads(body), expected)

        status, body = request(path, headers=headers)
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(body), expected)
        status, body = request("documents?limit=100", headers=headers)
        self.assertEqual(status, 200)
        self.assertIn(expected, json.loads(body)["items"])

    def test_publish_refuses_an_unconfirmed_or_missing_pdf(self):
        from app.catalog.storage import BUCKET, s3_client

        _, admin = self.account(admin=True)
        key = str(uuid4())
        status, body = self.upload(admin, key=key)
        self.assertEqual(status, 201, body)
        document_id = json.loads(body)["id"]
        with psycopg.connect() as connection:
            storage_key, = connection.execute(
                "UPDATE document_versions SET stored_at = NULL WHERE document_id = %s RETURNING storage_key",
                (document_id,),
            ).fetchone()
        self.assertEqual(self.publish(document_id, admin)[0], 409)

        self.assertEqual(self.upload(admin, key=key)[0], 201)
        s3_client().delete_object(Bucket=BUCKET, Key=storage_key)
        self.assertEqual(self.publish(document_id, admin)[0], 409)
        self.assertEqual(request(f"documents/{document_id}", headers={"Authorization": f"Bearer {admin}"})[0], 404)

    def test_publish_refuses_a_pdf_with_a_different_checksum(self):
        from app.catalog.storage import BUCKET, s3_client

        _, admin = self.account(admin=True)
        status, body = self.upload(admin)
        self.assertEqual(status, 201, body)
        document_id = json.loads(body)["id"]
        with psycopg.connect() as connection:
            storage_key, checksum = connection.execute(
                "SELECT storage_key, sha256 FROM document_versions WHERE document_id = %s", (document_id,),
            ).fetchone()

        replacement = self.file.replace(b"72 72", b"96 96")
        s3_client().put_object(
            Bucket=BUCKET, Key=storage_key, Body=replacement, Metadata={"sha256": checksum},
            ChecksumSHA256=b64encode(sha256(replacement).digest()).decode("ascii"),
        )
        self.assertEqual(self.publish(document_id, admin)[0], 503)
        self.assertEqual(request(f"documents/{document_id}", headers={"Authorization": f"Bearer {admin}"})[0], 404)

    def test_only_signed_in_readers_can_download_published_pdf_bytes(self):
        _, admin = self.account(admin=True)
        member_id, member = self.account()
        status, body = self.upload(admin)
        self.assertEqual(status, 201, body)
        document_id = json.loads(body)["id"]
        path = f"documents/{document_id}/download"
        headers = {"Authorization": f"Bearer {member}"}

        self.assertEqual(request(path, headers=headers)[0], 404)
        self.assertEqual(self.publish(document_id, admin)[0], 200)
        self.assertEqual(request(path)[0], 401)
        with open_response(path, headers=headers) as response:
            self.assertEqual(response.status, 200)
            self.assertEqual(response.headers.get_content_type(), "application/pdf")
            self.assertEqual(response.headers["Content-Disposition"], f'attachment; filename="{document_id}.pdf"')
            self.assertEqual(response.headers["Cache-Control"], "no-store")
            self.assertEqual(response.read(), self.file)

        with psycopg.connect() as connection:
            connection.execute("UPDATE users SET is_active = false WHERE id = %s", (member_id,))
        self.assertEqual(request(path, headers=headers)[0], 401)

    def test_download_refuses_a_missing_or_changed_object(self):
        from app.catalog.storage import BUCKET, s3_client

        _, admin = self.account(admin=True)
        status, body = self.upload(admin)
        self.assertEqual(status, 201, body)
        document_id = json.loads(body)["id"]
        self.assertEqual(self.publish(document_id, admin)[0], 200)
        path = f"documents/{document_id}/download"
        headers = {"Authorization": f"Bearer {admin}"}
        with psycopg.connect() as connection:
            storage_key, = connection.execute(
                "SELECT storage_key FROM document_versions WHERE document_id = %s", (document_id,),
            ).fetchone()

        replacement = self.file.replace(b"72 72", b"96 96")
        s3_client().put_object(Bucket=BUCKET, Key=storage_key, Body=replacement)
        self.assertEqual(request(path, headers=headers)[0], 503)
        s3_client().delete_object(Bucket=BUCKET, Key=storage_key)
        self.assertEqual(request(path, headers=headers)[0], 503)


    def test_reading_progress_is_private_and_version_specific(self):
        _, admin = self.account(admin=True)
        _, reader = self.account()
        _, other = self.account()
        pdf = blank_pdf(pages=3)
        status, body = self.upload(admin, data=pdf)
        self.assertEqual(status, 201, body)
        draft = json.loads(body)
        document_id, version_id = draft["id"], draft["version_id"]
        download_path = f"documents/{document_id}/download?include_progress=true"
        progress_path = f"documents/{document_id}/progress"

        def save(page, version=version_id, token=reader):
            headers = {"Content-Type": "application/json"}
            if token is not None:
                headers["Authorization"] = f"Bearer {token}"
            payload = json.dumps({"version_id": version, "page": page}).encode()
            req = Request(f"http://web/api/v1/{progress_path}", payload, headers, method="PUT")
            try:
                response = urlopen(req, timeout=30)
            except HTTPError as error:
                response = error
            with response:
                return response.status

        def position(token):
            with open_response(download_path, headers={"Authorization": f"Bearer {token}"}) as response:
                self.assertEqual(response.status, 200)
                self.assertEqual(response.headers["X-Document-Version"], version_id)
                self.assertEqual(response.headers["X-Page-Count"], "3")
                self.assertEqual(response.read(), pdf)
                return response.headers["X-Reading-Page"]

        self.assertEqual(save(2), 404)
        self.assertEqual(self.publish(document_id, admin)[0], 200)
        with psycopg.connect() as connection:
            self.assertEqual(connection.execute(
                "SELECT page_count FROM document_versions WHERE id = %s", (version_id,),
            ).fetchone(), (3,))
            connection.execute("UPDATE document_versions SET page_count = NULL WHERE id = %s", (version_id,))
        self.assertEqual(position(reader), "1")
        self.assertEqual(save(2, token=None), 401)
        self.assertEqual(save(4), 422)
        self.assertEqual(save(0), 422)
        self.assertEqual(save(2, version=str(uuid4())), 409)
        self.assertEqual(save(3), 204)
        self.assertEqual(position(reader), "3")
        self.assertEqual(position(other), "1")
        self.assertEqual(save(2), 204)
        self.assertEqual(position(reader), "2")


if __name__ == "__main__":
    unittest.main()
