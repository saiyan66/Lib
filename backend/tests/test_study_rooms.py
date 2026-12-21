"""Run through Nginx against the disposable library_study_rooms_test database."""

import json
import os
import secrets
import unittest
from concurrent.futures import ThreadPoolExecutor
from urllib.error import HTTPError
from urllib.request import Request, urlopen
from uuid import uuid4

import psycopg


def post(path, data, *, token=None, key=None):
    headers = {"Content-Type": "application/json"}
    if token is not None:
        headers["Authorization"] = f"Bearer {token}"
    if key is not None:
        headers["Idempotency-Key"] = str(key)
    req = Request(f"http://web/api/v1/{path}", json.dumps(data).encode(), headers, method="POST")
    try:
        response = urlopen(req, timeout=15)
    except HTTPError as error:
        response = error
    with response:
        return response.status, json.load(response)


class StudyRoomTests(unittest.TestCase):
    def setUp(self):
        if os.environ.get("PGDATABASE") != "library_study_rooms_test":
            raise RuntimeError("Use the dedicated library_study_rooms_test database")
        self.account_id, self.token = self.create_reader()

    def create_reader(self):
        credentials = {
            "email": f"room-test-{uuid4()}@example.com",
            "password": secrets.token_urlsafe(24),
        }
        status, account = post("auth/register", credentials)
        self.assertEqual(status, 201)
        status, session = post("auth/login", credentials)
        self.assertEqual(status, 200)
        return account["id"], session["access_token"]

    def test_room_creation_requires_authentication(self):
        self.assertEqual(post("study-rooms", {"name": "Reading group"}, key=uuid4())[0], 401)

    def test_invalid_names_and_missing_keys_are_rejected(self):
        for name in ("   ", "a" * 81, "room\u0000name"):
            with self.subTest(name=name):
                self.assertEqual(post("study-rooms", {"name": name}, token=self.token, key=uuid4())[0], 422)
        self.assertEqual(post("study-rooms", {"name": "Reading group"}, token=self.token)[0], 422)

    def test_concurrent_retry_creates_one_room_and_host_membership(self):
        key = uuid4()

        def create(_):
            return post("study-rooms", {"name": "  Reading group  "}, token=self.token, key=key)

        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(create, range(2)))
        self.assertEqual([status for status, _ in results], [201, 201], results)
        room = results[0][1]
        self.assertEqual(room, results[1][1])
        self.assertEqual(room["name"], "Reading group")
        self.assertEqual(post("study-rooms", {"name": "Another room"}, token=self.token, key=key)[0], 409)

        with psycopg.connect() as connection:
            rooms = connection.execute(
                "SELECT id::text, name FROM study_rooms WHERE host_id = %s", (self.account_id,),
            ).fetchall()
            memberships = connection.execute(
                "SELECT user_id::text FROM study_room_members WHERE room_id = %s", (room["id"],),
            ).fetchall()
        self.assertEqual(rooms, [(room["id"], "Reading group")])
        self.assertEqual(memberships, [(self.account_id,)])

    def test_a_retry_key_is_scoped_to_its_host(self):
        _, other_token = self.create_reader()
        key = uuid4()
        original_status, original = post("study-rooms", {"name": "Original group"}, token=self.token, key=key)
        other_status, other = post("study-rooms", {"name": "Other group"}, token=other_token, key=key)
        self.assertEqual((original_status, other_status), (201, 201))
        self.assertNotEqual(original["id"], other["id"])


if __name__ == "__main__":
    unittest.main()
