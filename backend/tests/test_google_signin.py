"""Run in the isolated library_google_test database with a Web client ID configured."""

import json
import os
import secrets
import time
import unittest
from http.cookies import SimpleCookie
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.request import Request, urlopen

import psycopg


def call(path, payload=None, *, post=False, token=None):
    headers = {"Content-Type": "application/json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    data = json.dumps(payload).encode() if payload is not None else None
    request = Request(f"http://web/api/v1/auth/{path}", data, headers, method="POST" if post else None)
    try:
        response = urlopen(request, timeout=10)
    except HTTPError as error:
        response = error
    with response:
        return response.status, response.headers, json.load(response)


class GoogleSignInTests(unittest.TestCase):
    def setUp(self):
        if os.environ.get("PGDATABASE") != "library_google_test":
            raise RuntimeError("Use the isolated library_google_test database")
        unique = secrets.token_hex(8)
        self.email = f"google-{unique}@example.com"
        self.subject = str(secrets.randbits(72))
        self.addCleanup(self.remove_account)

    def remove_account(self):
        with psycopg.connect() as connection:
            connection.execute("DELETE FROM users WHERE email = %s", (self.email,))

    def new_challenge(self):
        status, headers, body = call("google/challenge", post=True)
        self.assertEqual(status, 200)
        header = headers["Set-Cookie"]
        self.assertIn("HttpOnly", header)
        cookie = SimpleCookie(header)
        self.assertEqual(len(cookie), 1)
        key, value = next(iter(cookie.items()))
        self.assertNotEqual(value.value, body["nonce"])
        return body, f"{key}={value.value}"

    def exchange(self, nonce, cookie, **overrides):
        from fastapi import Request, Response

        from app.auth.google import GoogleCredential, google_sign_in

        claims = {"sub": self.subject, "email": self.email, "email_verified": True, "nonce": nonce}
        claims.update(overrides)
        request = Request({"type": "http", "headers": [(b"cookie", cookie.encode())]})
        with patch("app.auth.google.verify_google_credential", return_value=claims):
            return google_sign_in(GoogleCredential(credential="verified-test-token"), request, Response())

    def test_challenge_is_bound_to_browser(self):
        body, _ = self.new_challenge()
        self.assertEqual(body["client_id"], os.environ["GOOGLE_CLIENT_ID"])

    def test_first_and_returning_google_sign_in_use_the_same_account(self):
        body, cookie = self.new_challenge()
        token = self.exchange(body["nonce"], cookie)
        status, _, account = call("me", token=token.access_token)
        self.assertEqual(status, 200)
        self.assertEqual(account["email"], self.email)

        body, cookie = self.new_challenge()
        token = self.exchange(body["nonce"], cookie, email="updated@example.com")
        self.assertEqual(call("me", token=token.access_token)[2], account)
        self.assertEqual(call("login", {
            "email": self.email,
            "password": "unused fallback for missing accounts",
        })[0], 401)

    def test_replay_and_wrong_browser_are_rejected(self):
        from fastapi import HTTPException

        body, cookie = self.new_challenge()
        with self.assertRaises(HTTPException) as wrong_browser:
            self.exchange(body["nonce"], cookie.split("=", 1)[0] + "=different-browser")
        self.assertEqual(wrong_browser.exception.status_code, 401)
        self.exchange(body["nonce"], cookie)
        with self.assertRaises(HTTPException) as replay:
            self.exchange(body["nonce"], cookie)
        self.assertEqual(replay.exception.status_code, 401)

    def test_existing_password_account_is_not_linked(self):
        from fastapi import HTTPException

        password = secrets.token_urlsafe(24)
        self.assertEqual(call("register", {"email": self.email, "password": password})[0], 201)
        body, cookie = self.new_challenge()
        with self.assertRaises(HTTPException) as conflict:
            self.exchange(body["nonce"], cookie)
        self.assertEqual(conflict.exception.status_code, 409)
        with self.assertRaises(HTTPException) as replay:
            self.exchange(body["nonce"], cookie)
        self.assertEqual(replay.exception.status_code, 401)
        self.assertEqual(call("login", {"email": self.email, "password": password})[0], 200)

    def test_expired_challenge_is_rejected(self):
        from fastapi import HTTPException

        body, cookie = self.new_challenge()
        with psycopg.connect() as connection:
            connection.execute(
                "UPDATE google_signin_challenges SET expires_at = now() - interval '1 second' WHERE nonce = %s",
                (body["nonce"],),
            )
        with self.assertRaises(HTTPException) as expired:
            self.exchange(body["nonce"], cookie)
        self.assertEqual(expired.exception.status_code, 401)


class GoogleVerifierTests(unittest.TestCase):
    def test_google_verifier_accepts_small_clock_skew(self):
        from cryptography.hazmat.primitives import serialization
        from cryptography.hazmat.primitives.asymmetric import rsa
        from google.auth import crypt, jwt
        from google.auth.exceptions import InvalidValue

        from app.auth.google import verify_google_credential

        key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        private_key = key.private_bytes(
            serialization.Encoding.PEM,
            serialization.PrivateFormat.PKCS8,
            serialization.NoEncryption(),
        )
        public_key = key.public_key().public_bytes(
            serialization.Encoding.PEM,
            serialization.PublicFormat.SubjectPublicKeyInfo,
        )
        signer = crypt.RSASigner.from_string(private_key, key_id="clock-test")
        now = int(time.time())
        claims = {
            "iss": "https://accounts.google.com",
            "aud": os.environ["GOOGLE_CLIENT_ID"],
            "sub": "clock-test-subject",
            "iat": now + 16,
            "exp": now + 3600,
        }

        with patch("app.auth.google.id_token._fetch_certs", return_value={"clock-test": public_key}):
            self.assertEqual(verify_google_credential(jwt.encode(signer, claims).decode())["sub"], claims["sub"])
            with self.assertRaises(InvalidValue):
                verify_google_credential(jwt.encode(signer, {**claims, "iat": now + 60}).decode())
            with self.assertRaises(InvalidValue):
                verify_google_credential(jwt.encode(signer, {**claims, "aud": "wrong-client"}).decode())


if __name__ == "__main__":
    unittest.main()
