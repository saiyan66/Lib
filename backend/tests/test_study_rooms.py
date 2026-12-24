"""Run through Nginx against the disposable library_study_rooms_test database."""

import json
import os
import secrets
import unittest
from base64 import urlsafe_b64encode
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from urllib.error import HTTPError
from urllib.request import Request, urlopen
from uuid import UUID, uuid4

import psycopg


def request(path, data=None, *, token=None, key=None, method="GET"):
    headers = {"Content-Type": "application/json"}
    if token is not None:
        headers["Authorization"] = f"Bearer {token}"
    if key is not None:
        headers["Idempotency-Key"] = str(key)
    body = json.dumps(data).encode() if data is not None else None
    req = Request(f"http://web/api/v1/{path}", body, headers, method=method)
    try:
        response = urlopen(req, timeout=15)
    except HTTPError as error:
        response = error
    with response:
        return response.status, json.load(response)


def post(path, data, *, token=None, key=None):
    return request(path, data, token=token, key=key, method="POST")


class StudyRoomTests(unittest.TestCase):
    def setUp(self):
        if os.environ.get("PGDATABASE") != "library_study_rooms_test":
            raise RuntimeError("Use the dedicated library_study_rooms_test database")
        self.account_id, self.token = self.create_reader()

    def create_reader(self, email=None):
        credentials = {
            "email": email or f"room-test-{uuid4()}@example.com",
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

    def test_invalid_room_descriptions_and_visibility_are_rejected(self):
        for details in (
            {"description": "  \n  "},
            {"description": "a" * 501},
            {"description": "invalid\u0000description"},
            {"visibility": "unlisted"},
            {"visibility": None},
        ):
            with self.subTest(details=details):
                payload = {"name": "Reading group", **details}
                self.assertEqual(post("study-rooms", payload, token=self.token, key=uuid4())[0], 422)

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
        self.assertEqual(room["visibility"], "public")
        self.assertIsNone(room["description"])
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

    def test_private_room_metadata_and_membership_stay_private(self):
        _, outsider = self.create_reader()
        key = uuid4()
        payload = {"name": "Personal study", "description": "  Review chapter one.  ", "visibility": "private"}
        status, room = post("study-rooms", payload, token=self.token, key=key)
        self.assertEqual(status, 201)
        self.assertEqual(room["description"], "Review chapter one.")
        self.assertEqual(room["visibility"], "private")
        self.assertEqual(post("study-rooms", {**payload, "description": room["description"]}, token=self.token, key=key), (201, room))
        for changes in ({"visibility": "public"}, {"description": "A new description"}):
            self.assertEqual(post("study-rooms", {**payload, **changes}, token=self.token, key=key)[0], 409)

        path = f"study-rooms/{room['id']}"
        status, directory = request("study-rooms", token=self.token)
        self.assertEqual(status, 200)
        card = next(item for item in directory["items"] if item["id"] == room["id"])
        self.assertEqual((card["access"], card["visibility"], card["description"]), ("host", "private", room["description"]))
        self.assertTrue(card["is_open"])
        status, detail = request(path, token=self.token)
        self.assertEqual(status, 200)
        self.assertEqual((detail["visibility"], detail["description"]), ("private", room["description"]))
        self.assertEqual([member["user_id"] for member in detail["members"]], [self.account_id])
        self.assertEqual(post(f"{path}/timer/start", None, token=self.token)[0], 200)

        status, directory = request("study-rooms?limit=100", token=outsider)
        self.assertEqual(status, 200)
        self.assertNotIn(room["id"], [item["id"] for item in directory["items"]])
        missing_path = f"study-rooms/{uuid4()}"
        self.assertEqual(request(path, token=outsider), request(missing_path, token=outsider))
        self.assertEqual(request(path, token=outsider)[0], 404)
        self.assertEqual(
            request(f"{path}/join-request", token=outsider, method="PUT"),
            request(f"{missing_path}/join-request", token=outsider, method="PUT"),
        )
        self.assertEqual(request(f"{path}/join-request", token=outsider, method="PUT")[0], 404)
        self.assertEqual(request(f"{path}/join-requests", token=self.token), (200, {"items": [], "next_offset": None}))

    def test_room_discovery_request_approval_and_membership(self):
        guest_id, guest = self.create_reader()
        _, other = self.create_reader()
        payload = {"name": "Joinable room", "description": "Read together.", "visibility": "public"}
        status, room = post("study-rooms", payload, token=self.token, key=uuid4())
        self.assertEqual(status, 201)
        room_id = room["id"]
        path = f"study-rooms/{room_id}"

        def check_access(token, expected):
            status, page = request("study-rooms", token=token)
            self.assertEqual(status, 200)
            card = next(item for item in page["items"] if item["id"] == room_id)
            self.assertEqual(card["access"], expected)
            self.assertEqual(card["visibility"], "public")
            self.assertEqual(card["description"], payload["description"])
            self.assertNotIn("email", card)

        self.assertEqual(request("study-rooms")[0], 401)
        check_access(guest, "available")
        check_access(self.token, "host")

        with ThreadPoolExecutor(max_workers=2) as pool:
            replies = list(pool.map(lambda _: request(f"{path}/join-request", token=guest, method="PUT"), range(2)))
        self.assertEqual(replies, [(200, {"access": "pending"})] * 2)
        check_access(guest, "pending")
        check_access(other, "available")
        self.assertEqual(request(f"{path}/join-requests", token=guest)[0], 404)
        status, requests = request(f"{path}/join-requests", token=self.token)
        self.assertEqual(status, 200)
        self.assertEqual([item["user_id"] for item in requests["items"]], [guest_id])

        decision_path = f"{path}/join-requests/{guest_id}"
        decision = {"decision": "approved"}
        self.assertEqual(request(decision_path, decision, token=other, method="PUT")[0], 404)
        for _ in range(2):
            self.assertEqual(request(decision_path, decision, token=self.token, method="PUT")[0], 200)
        self.assertEqual(request(decision_path, {"decision": "declined"}, token=self.token, method="PUT")[0], 409)
        check_access(guest, "member")
        self.assertEqual(request(f"{path}/join-request", token=guest, method="PUT"), (200, {"access": "member"}))
        self.assertEqual(request(f"{path}/join-requests", token=self.token)[1]["items"], [])
        with psycopg.connect() as connection:
            members = connection.execute(
                "SELECT user_id::text FROM study_room_members WHERE room_id = %s", (room_id,),
            ).fetchall()
        self.assertCountEqual([user_id for user_id, in members], [self.account_id, guest_id])

    def test_only_members_can_read_the_room_and_its_roster(self):
        guest_id, guest = self.create_reader()
        _, other = self.create_reader()
        status, room = post("study-rooms", {"name": "Private roster"}, token=self.token, key=uuid4())
        self.assertEqual(status, 201)
        room_id = room["id"]
        path = f"study-rooms/{room_id}"

        self.assertEqual(request(path)[0], 401)
        self.assertEqual(request(path, token=other), request(f"study-rooms/{uuid4()}", token=other))
        self.assertEqual(request(path, token=guest)[0], 404)
        self.assertEqual(request(f"{path}/join-request", token=guest, method="PUT")[0], 200)
        self.assertEqual(request(path, token=guest)[0], 404)

        status, detail = request(path, token=self.token)
        self.assertEqual(status, 200)
        self.assertEqual(detail["name"], room["name"])
        self.assertEqual([member["user_id"] for member in detail["members"]], [self.account_id])

        self.assertEqual(request(
            f"{path}/join-requests/{guest_id}", {"decision": "approved"}, token=self.token, method="PUT",
        )[0], 200)
        status, first = request(f"{path}?limit=1", token=guest)
        self.assertEqual(status, 200)
        self.assertEqual(first["next_offset"], 1)
        self.assertEqual(first["members"][0]["user_id"], self.account_id)
        self.assertTrue(first["members"][0]["is_host"])
        self.assertNotIn("@", first["members"][0]["display_name"])
        status, second = request(f"{path}?limit=1&offset=1", token=guest)
        self.assertEqual(status, 200)
        self.assertIsNone(second["next_offset"])
        self.assertEqual(second["members"][0]["user_id"], guest_id)
        self.assertFalse(second["members"][0]["is_host"])
        self.assertNotIn("email", second["members"][0])
        self.assertEqual(request(path, token=other)[0], 404)

        self.assertEqual(request(f"{path}/open", {"is_open": False}, token=self.token, method="PUT")[0], 200)
        for token in (self.token, guest):
            status, detail = request(path, token=token)
            self.assertEqual(status, 200)
            self.assertFalse(detail["is_open"])
            status, page = request("study-rooms", token=token)
            self.assertEqual(status, 200)
            self.assertIn(room_id, [item["id"] for item in page["items"]])
        self.assertEqual(request(path, token=other)[0], 404)
        self.assertNotIn(room_id, [item["id"] for item in request("study-rooms", token=other)[1]["items"]])

    def test_public_room_codes_use_the_existing_approval_flow(self):
        guest_id, guest = self.create_reader()
        _, room = post("study-rooms", {"name": "Share this room"}, token=self.token, key=uuid4())
        _, second = post("study-rooms", {"name": "Different public room"}, token=self.token, key=uuid4())
        _, private = post("study-rooms", {"name": "Private room", "visibility": "private"}, token=self.token, key=uuid4())
        room_path = f"study-rooms/{room['id']}"
        status, detail = request(room_path, token=self.token)
        self.assertEqual(status, 200)
        code = detail["join_code"]
        self.assertEqual(len(code), 22)
        self.assertNotEqual(code, request(f"study-rooms/{second['id']}", token=self.token)[1]["join_code"])
        self.assertIsNone(request(f"study-rooms/{private['id']}", token=self.token)[1]["join_code"])

        code_path = "study-rooms/join-by-code"
        self.assertEqual(request(code_path, {"code": code}, method="PUT")[0], 401)
        self.assertEqual(request(code_path, {"code": "wrong"}, token=guest, method="PUT")[0], 422)
        private_code = urlsafe_b64encode(UUID(private["id"]).bytes).decode().rstrip("=")
        unknown_code = urlsafe_b64encode(uuid4().bytes).decode().rstrip("=")
        unavailable = request(code_path, {"code": unknown_code}, token=guest, method="PUT")
        self.assertEqual(unavailable[0], 404)
        self.assertEqual(request(code_path, {"code": private_code}, token=guest, method="PUT"), unavailable)

        status, summary = request(code_path, {"code": f" {code} "}, token=guest, method="PUT")
        self.assertEqual(status, 200)
        self.assertEqual((summary["id"], summary["access"]), (room["id"], "pending"))
        self.assertEqual(request(code_path, {"code": code}, token=guest, method="PUT"), (200, summary))
        self.assertEqual(request(room_path, token=guest)[0], 404)
        status, review = request(f"{room_path}/join-requests", token=self.token)
        self.assertEqual(status, 200)
        self.assertEqual([item["user_id"] for item in review["items"]], [guest_id])
        self.assertEqual(request(
            f"{room_path}/join-requests/{guest_id}", {"decision": "approved"}, token=self.token, method="PUT",
        )[0], 200)
        self.assertEqual(request(code_path, {"code": code}, token=guest, method="PUT")[1]["access"], "member")
        self.assertIsNone(request(room_path, token=guest)[1]["join_code"])
        self.assertEqual(request(f"{room_path}/open", {"is_open": False}, token=self.token, method="PUT")[0], 200)
        self.assertEqual(request(code_path, {"code": code}, token=guest, method="PUT"), unavailable)
        self.assertEqual(request(room_path, token=guest)[0], 200)

    def test_private_invitations_are_delivered_and_decided_by_the_recipient_only(self):
        email = f"invitee-{uuid4()}@example.com"
        guest_id, guest = self.create_reader(email)
        _, outsider = self.create_reader()
        payload = {"name": "Private reading", "description": "Read chapter two.", "visibility": "private"}
        _, room = post("study-rooms", payload, token=self.token, key=uuid4())
        _, second = post("study-rooms", {**payload, "name": "Decline this room"}, token=self.token, key=uuid4())
        _, public = post("study-rooms", {"name": "Public reading"}, token=self.token, key=uuid4())
        path = f"study-rooms/{room['id']}"
        send = f"{path}/invitations"
        inbox = "study-room-invitations"
        invite = {"email": email.upper()}

        self.assertEqual(post(send, invite)[0], 401)
        self.assertEqual(post(send, invite, token=outsider)[0], 404)
        self.assertEqual(post(f"study-rooms/{public['id']}/invitations", invite, token=self.token)[0], 404)
        self.assertEqual(post(send, {"email": "unknown@example.com"}, token=self.token)[0], 404)
        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(lambda _: post(send, invite, token=self.token), range(2)))
        self.assertEqual(results, [(200, {"status": "pending"})] * 2)
        self.assertEqual(post(f"study-rooms/{second['id']}/invitations", invite, token=self.token)[0], 200)
        self.assertEqual(request(inbox)[0], 401)
        for token in (outsider, self.token):
            self.assertEqual(request(inbox, token=token), (200, {"items": [], "next_offset": None}))
        self.assertEqual(request(path, token=guest)[0], 404)
        self.assertNotIn(room["id"], [item["id"] for item in request("study-rooms?limit=100", token=guest)[1]["items"]])
        self.assertEqual(request(f"{path}/join-request", token=guest, method="PUT")[0], 404)

        status, page = request(f"{inbox}?limit=1", token=guest)
        self.assertEqual(status, 200)
        self.assertEqual(page["next_offset"], 1)
        self.assertEqual(page["items"][0]["room"]["id"], second["id"])
        _, next_page = request(f"{inbox}?limit=1&offset=1", token=guest)
        self.assertIsNone(next_page["next_offset"])
        opportunity = next_page["items"][0]
        self.assertEqual(opportunity["room"]["id"], room["id"])
        self.assertEqual(opportunity["room"]["description"], payload["description"])
        decision_path = f"{inbox}/{opportunity['id']}"
        acceptance = {"decision": "accepted"}
        decline = {"decision": "declined"}
        for token in (outsider, self.token):
            self.assertEqual(request(decision_path, acceptance, token=token, method="PUT")[0], 404)
        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(lambda _: request(decision_path, acceptance, token=guest, method="PUT"), range(2)))
        self.assertEqual(results, [(200, {"status": "accepted"})] * 2)
        self.assertEqual(request(decision_path, decline, token=guest, method="PUT")[0], 409)
        self.assertEqual(post(send, invite, token=self.token)[0], 409)
        status, detail = request(path, token=guest)
        self.assertEqual(status, 200)
        self.assertCountEqual([member["user_id"] for member in detail["members"]], [self.account_id, guest_id])
        self.assertEqual(request(path, token=outsider)[0], 404)

        pending = request(inbox, token=guest)[1]["items"]
        self.assertEqual([item["room"]["id"] for item in pending], [second["id"]])
        self.assertEqual(
            request(f"{inbox}/{pending[0]['id']}", decline, token=guest, method="PUT"),
            (200, {"status": "declined"}),
        )
        self.assertEqual(request(f"study-rooms/{second['id']}", token=guest)[0], 404)
        self.assertEqual(request(inbox, token=guest), (200, {"items": [], "next_offset": None}))

    def test_host_starts_one_timer_that_members_can_read(self):
        guest_id, guest = self.create_reader()
        status, room = post("study-rooms", {"name": "Shared timer"}, token=self.token, key=uuid4())
        self.assertEqual(status, 201)
        room_id = room["id"]
        path = f"study-rooms/{room_id}"
        start = f"{path}/timer/start"

        self.assertEqual(request(start, method="POST")[0], 401)
        self.assertIsNone(request(path, token=self.token)[1]["timer"])
        self.assertEqual(request(f"{path}/join-request", token=guest, method="PUT")[0], 200)
        self.assertEqual(request(
            f"{path}/join-requests/{guest_id}", {"decision": "approved"}, token=self.token, method="PUT",
        )[0], 200)
        self.assertEqual(request(start, token=guest, method="POST")[0], 404)
        self.assertEqual(request(f"{path}/open", {"is_open": False}, token=self.token, method="PUT")[0], 200)

        def start_timer(_):
            return request(start, token=self.token, method="POST")

        with ThreadPoolExecutor(max_workers=2) as pool:
            first, second = pool.map(start_timer, range(2))
        status, timer = first
        self.assertEqual(status, 200)
        self.assertEqual(first, second)
        started_at = datetime.fromisoformat(timer["started_at"])
        ends_at = datetime.fromisoformat(timer["ends_at"])
        self.assertEqual(ends_at - started_at, timedelta(minutes=25))
        self.assertEqual(started_at.utcoffset(), timedelta(0))

        status, detail = request(path, token=guest)
        self.assertEqual(status, 200)
        self.assertEqual(detail["timer"], timer)
        self.assertGreaterEqual(datetime.fromisoformat(detail["server_time"]), started_at)

        with psycopg.connect() as connection:
            connection.execute(
                """UPDATE study_rooms
                   SET timer_started_at = now() - interval '26 minutes',
                       timer_ends_at = now() - interval '1 minute'
                   WHERE id = %s""",
                (room_id,),
            )
        expired = request(path, token=guest)[1]
        self.assertLess(
            datetime.fromisoformat(expired["timer"]["ends_at"]), datetime.fromisoformat(expired["server_time"]),
        )
        status, restarted = start_timer(0)
        self.assertEqual(status, 200)
        self.assertGreater(datetime.fromisoformat(restarted["ends_at"]), ends_at)
        self.assertEqual(request(path, token=guest)[1]["timer"], restarted)

    def test_closed_rooms_hide_from_nonmembers_and_declined_requests_stay_declined(self):
        guest_id, guest = self.create_reader()
        _, other = self.create_reader()
        _, room = post("study-rooms", {"name": "Closing room"}, token=self.token, key=uuid4())
        path = f"study-rooms/{room['id']}"
        self.assertEqual(request(f"{path}/join-request", token=guest, method="PUT")[0], 200)
        self.assertEqual(request(f"{path}/join-requests/{guest_id}", {"decision": "declined"}, token=self.token, method="PUT")[0], 200)
        self.assertEqual(request(f"{path}/join-request", token=guest, method="PUT"), (200, {"access": "declined"}))

        self.assertEqual(request(f"{path}/open", {"is_open": False}, token=guest, method="PUT")[0], 404)
        self.assertEqual(request(f"{path}/open", {"is_open": False}, token=self.token, method="PUT")[0], 200)
        self.assertEqual(request(f"{path}/join-request", token=other, method="PUT")[0], 404)
        _, observed = request("study-rooms", token=other)
        self.assertNotIn(room["id"], [item["id"] for item in observed["items"]])
        _, hosted = request("study-rooms", token=self.token)
        self.assertFalse(next(item for item in hosted["items"] if item["id"] == room["id"])["is_open"])

        self.assertEqual(request(f"{path}/open", {"is_open": True}, token=self.token, method="PUT")[0], 200)
        self.assertEqual(request(f"{path}/join-request", token=other, method="PUT"), (200, {"access": "pending"}))

    def test_host_can_page_through_pending_requests(self):
        first_id, first = self.create_reader()
        second_id, second = self.create_reader()
        _, room = post("study-rooms", {"name": "Requests room"}, token=self.token, key=uuid4())
        path = f"study-rooms/{room['id']}"
        for token in (first, second):
            self.assertEqual(request(f"{path}/join-request", token=token, method="PUT")[0], 200)
        status, page = request(f"{path}/join-requests?limit=1", token=self.token)
        self.assertEqual(status, 200)
        self.assertEqual(page["items"][0]["user_id"], first_id)
        self.assertEqual(page["next_offset"], 1)
        status, page = request(f"{path}/join-requests?limit=1&offset=1", token=self.token)
        self.assertEqual(status, 200)
        self.assertEqual(page["items"][0]["user_id"], second_id)
        self.assertIsNone(page["next_offset"])


if __name__ == "__main__":
    unittest.main()
