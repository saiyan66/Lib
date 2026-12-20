"""Run against the separate library_registration_test Compose database."""

import json
import os
import secrets
import unittest
from concurrent.futures import ThreadPoolExecutor
from urllib.error import HTTPError
from urllib.request import Request, urlopen

import psycopg


def request(path, payload=None, token=None):
    headers = {"Content-Type": "application/json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    data = json.dumps(payload).encode() if payload is not None else None
    try:
        response = urlopen(Request(f"http://web/api/v1/auth/{path}", data, headers), timeout=10)
    except HTTPError as error:
        response = error
    with response:
        return response.status, json.load(response)


class RegistrationTests(unittest.TestCase):
    def setUp(self):
        if os.environ.get("PGDATABASE") != "library_registration_test":
            raise RuntimeError("Use the isolated library_registration_test database")
        self.email = f"reader-{secrets.token_hex(8)}@example.com"
        self.password = secrets.token_urlsafe(24)
        self.addCleanup(self.remove_account)

    def remove_account(self):
        with psycopg.connect() as connection:
            connection.execute("DELETE FROM users WHERE email = %s", (self.email,))

    def register(self, email=None, password=None):
        return request("register", {
            "email": self.email if email is None else email,
            "password": self.password if password is None else password,
        })

    def test_register_then_sign_in(self):
        status, account = self.register(email=self.email.upper())
        self.assertEqual(status, 201)
        self.assertEqual(set(account), {"id", "email"})
        self.assertEqual(account["email"], self.email)
        with psycopg.connect() as connection:
            stored_hash, = connection.execute(
                "SELECT password_hash FROM users WHERE email = %s", (self.email,)
            ).fetchone()
        self.assertTrue(stored_hash.startswith("$argon2id$"))
        self.assertNotEqual(stored_hash, self.password)
        status, payload = request("login", {"email": self.email, "password": self.password})
        self.assertEqual(status, 200)
        self.assertEqual(request("me", token=payload["access_token"]), (200, account))

    def test_concurrent_duplicate_registration(self):
        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(self.register, (self.email, self.email.upper())))
        self.assertCountEqual([status for status, _ in results], [201, 409])

    def test_invalid_registration_leaves_no_account(self):
        for invalid in ("short", "a" * 129):
            with self.subTest(length=len(invalid)):
                status, body = self.register(password=invalid)
                self.assertEqual(status, 422)
                self.assertNotIn(invalid, json.dumps(body))
        self.assertEqual(self.register(email="invalid-email")[0], 422)
        self.assertEqual(self.register()[0], 201)

    def test_unknown_account_and_wrong_password_share_login_error(self):
        missing_account = request("login", {"email": self.email, "password": self.password})
        self.assertEqual(self.register()[0], 201)
        wrong_password = request("login", {"email": self.email, "password": "incorrect-password"})
        with psycopg.connect() as connection:
            connection.execute("UPDATE users SET is_active = false WHERE email = %s", (self.email,))
        inactive_account = request("login", {"email": self.email, "password": self.password})
        self.assertEqual(missing_account, (401, {"detail": "Invalid email or password"}))
        self.assertEqual(wrong_password, missing_account)
        self.assertEqual(inactive_account, missing_account)

    def test_malformed_credentials_do_not_echo_password(self):
        for path in ("register", "login"):
            for payload in ({"password": self.password}, [self.password]):
                with self.subTest(path=path, payload_type=type(payload).__name__):
                    status, body = request(path, payload)
                    self.assertEqual(status, 422)
                    self.assertFalse(self.password in json.dumps(body), "Validation echoed a password")


if __name__ == "__main__":
    unittest.main()
