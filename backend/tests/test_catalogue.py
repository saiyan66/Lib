"""Run through Nginx in a disposable Compose project using library_catalogue_test."""

import json
import os
import secrets
import unittest
from urllib.error import HTTPError
from urllib.request import Request, urlopen
from uuid import UUID, uuid4

import psycopg

from app.auth.credentials import password_hasher


def request(path, *, token=None, payload=None):
    headers = {}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    data = None
    if payload is not None:
        headers["Content-Type"] = "application/json"
        data = json.dumps(payload).encode()
    try:
        response = urlopen(Request(f"http://web/api/v1{path}", data=data, headers=headers), timeout=10)
    except HTTPError as error:
        response = error
    with response:
        return response.status, response.headers, json.load(response)


def execute(statement, parameters):
    with psycopg.connect() as connection:
        connection.execute(statement, parameters)


class CatalogueTests(unittest.TestCase):
    def setUp(self):
        if os.environ.get("PGDATABASE") != "library_catalogue_test":
            raise RuntimeError("Use the dedicated library_catalogue_test database")

        self.user_id, self.email, self.token = self.create_reader()

    def create_reader(self):
        user_id = uuid4()
        email = f"reader-{user_id.hex}@example.com"
        password = secrets.token_urlsafe(24)
        execute(
            "INSERT INTO users (id, email, password_hash) VALUES (%s, %s, %s)",
            (user_id, email, password_hasher.hash(password)),
        )
        self.addCleanup(execute, "DELETE FROM users WHERE id = %s", (user_id,))
        status, _, body = request("/auth/login", payload={"email": email, "password": password})
        self.assertEqual(status, 200)
        return user_id, email, body["access_token"]

    def test_empty_catalogue(self):
        status, _, body = request("/documents", token=self.token)
        self.assertEqual(status, 200)
        self.assertEqual(body, {"items": [], "next_offset": None})

    def test_only_published_documents_appear_in_stable_pages(self):
        first = UUID(int=1)
        second = UUID(int=2)
        draft = UUID(int=3)
        third = UUID(int=4)
        fixtures = [
            (second, "Calculus", "ebook"),
            (first, "Calculus", "note"),
            (third, "Physics", "ebook"),
        ]
        for document_id, title, kind in fixtures:
            execute(
                "INSERT INTO documents (id, title, kind, is_published) VALUES (%s, %s, %s, true)",
                (document_id, title, kind),
            )
            self.addCleanup(execute, "DELETE FROM documents WHERE id = %s", (document_id,))
        execute("INSERT INTO documents (id, title, kind) VALUES (%s, %s, %s)", (draft, "Algebra", "note"))
        self.addCleanup(execute, "DELETE FROM documents WHERE id = %s", (draft,))

        status, _, first_page = request("/documents?limit=2", token=self.token)
        self.assertEqual(status, 200)
        self.assertEqual(first_page, {
            "items": [
                {"id": str(first), "title": "Calculus", "kind": "note"},
                {"id": str(second), "title": "Calculus", "kind": "ebook"},
            ],
            "next_offset": 2,
        })
        status, _, second_page = request("/documents?limit=2&offset=2", token=self.token)
        self.assertEqual(status, 200)
        self.assertEqual(second_page, {
            "items": [{"id": str(third), "title": "Physics", "kind": "ebook"}],
            "next_offset": None,
        })
        _, _, another_token = self.create_reader()
        status, _, another_page = request("/documents?limit=2", token=another_token)
        self.assertEqual(status, 200)
        self.assertEqual(another_page, first_page)

    def test_unauthenticated_request_is_rejected(self):
        status, headers, _ = request("/documents")
        self.assertEqual(status, 401)
        self.assertEqual(headers["WWW-Authenticate"], "Bearer")

    def test_published_document_detail_returns_only_catalogue_metadata(self):
        document_id = uuid4()
        execute(
            "INSERT INTO documents (id, title, kind, is_published) VALUES (%s, %s, %s, true)",
            (document_id, "Calculus", "ebook"),
        )
        self.addCleanup(execute, "DELETE FROM documents WHERE id = %s", (document_id,))

        status, headers, body = request(f"/documents/{document_id}", token=self.token)
        self.assertEqual(status, 200)
        self.assertEqual(headers["Cache-Control"], "no-store")
        self.assertEqual(body, {"id": str(document_id), "title": "Calculus", "kind": "ebook"})

    def test_document_detail_hides_drafts_and_missing_documents(self):
        draft_id = uuid4()
        execute("INSERT INTO documents (id, title, kind) VALUES (%s, %s, %s)", (draft_id, "Algebra", "note"))
        self.addCleanup(execute, "DELETE FROM documents WHERE id = %s", (draft_id,))

        for document_id in (draft_id, uuid4()):
            with self.subTest(document_id=document_id):
                status, headers, body = request(f"/documents/{document_id}", token=self.token)
                self.assertEqual(status, 404)
                self.assertEqual(headers["Cache-Control"], "no-store")
                self.assertEqual(body, {"detail": "Document not found"})

    def test_document_detail_requires_an_active_signed_in_account(self):
        path = f"/documents/{uuid4()}"
        status, headers, _ = request(path)
        self.assertEqual(status, 401)
        self.assertEqual(headers["WWW-Authenticate"], "Bearer")

        execute("UPDATE users SET is_active = false WHERE id = %s", (self.user_id,))
        status, _, _ = request(path, token=self.token)
        self.assertEqual(status, 401)

    def test_document_detail_rejects_invalid_uuid(self):
        status, _, _ = request("/documents/invalid-uuid", token=self.token)
        self.assertEqual(status, 422)

    def test_deactivated_account_loses_catalogue_access(self):
        execute("UPDATE users SET is_active = false WHERE id = %s", (self.user_id,))
        status, _, _ = request("/documents", token=self.token)
        self.assertEqual(status, 401)

    def test_invalid_pagination_is_rejected(self):
        for query in ("limit=0", "limit=101", "offset=-1", "offset=9223372036854775808"):
            with self.subTest(query=query):
                status, _, _ = request(f"/documents?{query}", token=self.token)
                self.assertEqual(status, 422)

    def test_valid_offset_beyond_end_returns_empty_page(self):
        status, _, body = request("/documents?offset=2147483648", token=self.token)
        self.assertEqual(status, 200)
        self.assertEqual(body, {"items": [], "next_offset": None})

    def test_me_still_returns_the_same_account_fields(self):
        status, _, body = request("/auth/me", token=self.token)
        self.assertEqual(status, 200)
        self.assertEqual(body, {"id": str(self.user_id), "email": self.email})


if __name__ == "__main__":
    unittest.main()
