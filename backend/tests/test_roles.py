"""Run against the isolated library_roles_test Compose database."""

import asyncio
import json
import os
import secrets
import subprocess
import sys
import unittest
from typing import Annotated
from urllib.request import Request, urlopen
from uuid import uuid4

import psycopg
from fastapi import Depends, FastAPI
from psycopg.errors import CheckViolation


def auth_request(path, *, payload=None, token=None):
    headers = {"Content-Type": "application/json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    data = json.dumps(payload).encode() if payload is not None else None
    with urlopen(Request(f"http://web/api/v1/auth/{path}", data, headers), timeout=10) as response:
        return response.status, json.load(response)


def execute(statement, parameters):
    with psycopg.connect() as connection:
        rows = connection.execute(statement, parameters)
        return rows.fetchone() if rows.description else None


def grant_admin(account_id):
    return subprocess.run(
        [sys.executable, "-m", "app.auth.grant_admin", account_id],
        capture_output=True,
        text=True,
        timeout=10,
    )


def admin_request(api, token=None):
    messages = []
    headers = [(b"authorization", f"Bearer {token}".encode())] if token else []
    scope = {"type": "http", "method": "GET", "path": "/admin", "headers": headers, "query_string": b""}

    async def receive():
        return {"type": "http.request", "body": b""}

    async def send(message):
        messages.append(message)

    asyncio.run(api(scope, receive, send))
    return messages[0]["status"], json.loads(messages[1]["body"])


class AccountRoleTests(unittest.TestCase):
    def setUp(self):
        if os.environ.get("PGDATABASE") != "library_roles_test":
            raise RuntimeError("Use the isolated library_roles_test database")
        self.email = f"role-test-{secrets.token_hex(8)}@example.com"
        self.password = secrets.token_urlsafe(24)
        self.addCleanup(execute, "DELETE FROM users WHERE email = %s", (self.email,))
        status, self.account = auth_request("register", payload={
            "email": self.email,
            "password": self.password,
            "role": "admin",
        })
        self.assertEqual(status, 201)
        self.account_id = self.account["id"]

    def access_token(self):
        status, body = auth_request("login", payload={"email": self.email, "password": self.password})
        self.assertEqual(status, 200)
        return body["access_token"]

    def test_registration_cannot_set_role_and_me_keeps_its_contract(self):
        self.assertEqual(execute("SELECT role FROM users WHERE id = %s", (self.account_id,)), ("member",))
        status, body = auth_request("me", token=self.access_token())
        self.assertEqual(status, 200)
        self.assertEqual(body, {"id": self.account_id, "email": self.email})

    def test_admin_dependency_enforces_the_current_database_role(self):
        from app.auth.dependencies import AuthenticatedAccount, require_admin

        api = FastAPI()

        @api.get("/admin")
        def admin(account: Annotated[AuthenticatedAccount, Depends(require_admin)]):
            return {"id": str(account.id), "role": account.role}

        token = self.access_token()
        self.assertEqual(admin_request(api)[0], 401)
        self.assertEqual(admin_request(api, token), (403, {"detail": "Admin access required"}))
        self.assertEqual(auth_request("me?include_role=true", token=token), (200, {**self.account, "role": "member"}))

        for _ in range(2):
            grant = grant_admin(self.account_id)
            self.assertEqual(grant.returncode, 0, grant.stderr)
        self.assertEqual(admin_request(api, token), (200, {"id": self.account_id, "role": "admin"}))
        self.assertEqual(auth_request("me?include_role=true", token=token), (200, {**self.account, "role": "admin"}))

        execute("UPDATE users SET is_active = false WHERE id = %s", (self.account_id,))
        self.assertEqual(admin_request(api, token)[0], 401)

    def test_cli_rejects_missing_and_inactive_accounts(self):
        execute("UPDATE users SET is_active = false WHERE id = %s", (self.account_id,))
        for account_id in (self.account_id, str(uuid4())):
            with self.subTest(account_id=account_id):
                grant = grant_admin(account_id)
                self.assertEqual(grant.returncode, 2, grant.stderr)
                self.assertIn("Active account not found", grant.stderr)
        self.assertEqual(execute("SELECT role FROM users WHERE id = %s", (self.account_id,)), ("member",))

    def test_database_rejects_unknown_roles(self):
        with self.assertRaises(CheckViolation):
            execute("UPDATE users SET role = 'editor' WHERE id = %s", (self.account_id,))


if __name__ == "__main__":
    unittest.main()
