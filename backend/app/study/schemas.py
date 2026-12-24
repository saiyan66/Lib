from uuid import UUID

from pydantic import BaseModel

from app.study.models import RoomVisibility


class RoomMetadata(BaseModel):
    id: UUID
    name: str
    description: str | None
    visibility: RoomVisibility
