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
from urllib.error import HTTPError
from urllib.request import Request, urlopen
from uuid import uuid4

import psycopg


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
