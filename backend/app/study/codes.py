from base64 import urlsafe_b64decode, urlsafe_b64encode
from uuid import UUID


def room_code(room_id: UUID) -> str:
    return urlsafe_b64encode(room_id.bytes).decode("ascii").rstrip("=")


def room_id_from_code(code: str) -> UUID | None:
    # Codes have 22 URL-safe characters, validated by the request schema.
    room_id = UUID(bytes=urlsafe_b64decode(code + "=="))
    return room_id if room_code(room_id) == code else None
